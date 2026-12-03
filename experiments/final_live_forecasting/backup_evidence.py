"""Non-destructive local backup of the local-only SentinelGraph evidence, with SHA-256 manifests and a restore test.

    python experiments/final_live_forecasting/backup_evidence.py create --repo <primary checkout> --dest <new dir>
    python experiments/final_live_forecasting/backup_evidence.py verify --dest <backup dir> --scratch <empty short dir>

``create`` only reads the sources. It writes into ``--dest``, which must not exist yet:

- ``trees/<name>.zip`` holds each evidence tree. ``manifests/<name>.tsv`` holds one row per file (path, bytes, sha256),
  hashed from the source *before* zipping and hashed again after zipping. A source that changes while it is read is
  an error.
- ``git/all-refs.bundle`` is the full history of every local and remote-tracking ref. ``git/local-only.bundle`` holds
  the branches whose commits are on no remote. ``git/refs.tsv`` lists every ref and its SHA.
- ``patches/`` holds the uncommitted working-tree changes of the given worktrees (``git diff`` plus untracked files).
- ``files/`` holds single files copied byte for byte.
- ``BACKUP.json`` records provenance (host, time, source paths, git HEADs, tool hash) and every archive's SHA-256.

``verify`` restores everything into ``--scratch``. It extracts every ZIP and re-hashes every file against its
manifest, clones both bundles and checks every ref SHA, and re-hashes the copied files. It writes ``RESTORE-TEST.json``
into the backup. Nothing outside ``--dest`` and ``--scratch`` is written.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

SCHEMA = "sg-evidence-backup/1.0"
CHUNK = 1 << 20


def long(path: Path) -> str:
    """Windows extended-length path (evidence trees nest past 260 characters)."""
    p = str(Path(path).resolve())
    return "\\\\?\\" + p if os.name == "nt" and not p.startswith("\\\\?\\") else p


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(long(path), "rb") as f:
        while block := f.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def walk(root: Path) -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(long(root)):
        dirnames.sort()
        for name in sorted(filenames):
            out.append(Path(dirpath[4:] if dirpath.startswith("\\\\?\\") else dirpath) / name)
    return out


def manifest(root: Path) -> list[tuple[str, int, str]]:
    rows = []
    for p in walk(root):
        rel = p.relative_to(root).as_posix()
        rows.append((rel, os.path.getsize(long(p)), sha256(p)))
    return rows


def write_tsv(path: Path, rows):
    path.write_text("path\tbytes\tsha256\n" + "".join(f"{a}\t{b}\t{c}\n" for a, b, c in rows), encoding="utf-8",
                    newline="\n")


def read_tsv(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()[1:]
    return [(a, int(b), c) for a, b, c in (line.split("\t") for line in lines)]


def git(*args, cwd=None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def zip_tree(root: Path, rows, out: Path):
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for rel, _, _ in rows:
            src = root / rel
            info = zipfile.ZipInfo(rel, date_time=time.localtime(os.path.getmtime(long(src)))[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(long(src), "rb") as f, z.open(info, "w", force_zip64=True) as w:
                shutil.copyfileobj(f, w, CHUNK)


def create(args):
    repo, dest = Path(args.repo).resolve(), Path(args.dest).resolve()
    if dest.exists():
        raise SystemExit(f"{dest} exists; a backup is never written over another")
    for sub in ("trees", "manifests", "git", "patches", "files"):
        (dest / sub).mkdir(parents=True)
    record = dict(schema=SCHEMA, created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), host=platform.node(),
                  python=sys.version.split()[0], tool=Path(__file__).name, tool_sha256=sha256(Path(__file__)),
                  repo=str(repo), repo_head=git("rev-parse", "HEAD", cwd=repo).strip(),
                  repo_branch=git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo).strip(),
                  origin_main=subprocess.run(["git", "rev-parse", "--verify", "-q", "origin/main"], cwd=repo,
                                             capture_output=True, text=True).stdout.strip() or None, trees={}, git={}, patches={}, files={})
    for spec in args.tree:
        name, rel = spec.split("=", 1)
        root = (repo / rel).resolve() if not Path(rel).is_absolute() else Path(rel)
        t0 = time.time()
        before = manifest(root)
        zip_tree(root, before, dest / "trees" / f"{name}.zip")
        after = manifest(root)
        if before != after:
            raise SystemExit(f"{root} changed while it was archived")
        write_tsv(dest / "manifests" / f"{name}.tsv", before)
        record["trees"][name] = dict(source=str(root), files=len(before), bytes=sum(r[1] for r in before),
                                     zip=f"trees/{name}.zip", zip_sha256=sha256(dest / "trees" / f"{name}.zip"),
                                     manifest=f"manifests/{name}.tsv",
                                     manifest_sha256=sha256(dest / "manifests" / f"{name}.tsv"),
                                     seconds=round(time.time() - t0, 1))
        print(f"tree {name}: {len(before)} files", flush=True)
    refs = [line.split(" ", 1) for line in git("for-each-ref", "--format=%(objectname) %(refname)", cwd=repo).splitlines()]
    (dest / "git" / "refs.tsv").write_text("".join(f"{r}\t{s}\n" for s, r in refs), encoding="utf-8", newline="\n")
    local_only = [r for s, r in refs if r.startswith("refs/heads/") and
                  git("rev-list", "--count", r, "--not", "--remotes", cwd=repo).strip() != "0"]
    git("bundle", "create", str(dest / "git" / "all-refs.bundle"), "--all", cwd=repo)
    git("bundle", "create", str(dest / "git" / "local-only.bundle"), *local_only, cwd=repo)
    record["git"] = dict(refs=len(refs), local_only=local_only,
                         local_only_unique_commits={r: git("rev-list", r, "--not", "--remotes", cwd=repo).split()
                                                    for r in local_only},
                         bundles={b: sha256(dest / "git" / b) for b in ("all-refs.bundle", "local-only.bundle")},
                         refs_tsv_sha256=sha256(dest / "git" / "refs.tsv"))
    for spec in args.worktree_patch:
        name, rel = spec.split("=", 1)
        wt = (repo / rel).resolve()
        status = git("status", "--porcelain", cwd=wt)
        if not status.strip():
            continue
        pdir = dest / "patches" / name
        pdir.mkdir()
        (pdir / "tracked.diff").write_bytes(subprocess.run(["git", "diff", "--binary", "HEAD"], cwd=wt, check=True,
                                                           capture_output=True).stdout)
        untracked = git("ls-files", "--others", "--exclude-standard", cwd=wt).splitlines()
        for u in untracked:
            (pdir / "untracked" / u).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(long(wt / u), long(pdir / "untracked" / u))
        rows = manifest(pdir)
        write_tsv(dest / "manifests" / f"patch-{name}.tsv", rows)
        record["patches"][name] = dict(worktree=str(wt), base=git("rev-parse", "HEAD", cwd=wt).strip(),
                                       status=status.splitlines(), untracked=untracked, files=len(rows),
                                       manifest=f"manifests/patch-{name}.tsv")
    for spec in args.file:
        name, rel = spec.split("=", 1)
        src = (repo / rel).resolve() if not Path(rel).is_absolute() else Path(rel)
        shutil.copy2(long(src), long(dest / "files" / name))
        record["files"][name] = dict(source=str(src), bytes=src.stat().st_size, sha256=sha256(src))
        if sha256(dest / "files" / name) != record["files"][name]["sha256"]:
            raise SystemExit(f"copy of {src} differs")
    (dest / "BACKUP.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: (len(v) if isinstance(v, dict) else v) for k, v in record.items()}, indent=1))


def verify(args):
    dest, scratch = Path(args.dest).resolve(), Path(args.scratch).resolve()
    if scratch.exists() and any(scratch.iterdir()):
        raise SystemExit(f"{scratch} is not empty")
    scratch.mkdir(parents=True, exist_ok=True)
    record = json.loads((dest / "BACKUP.json").read_text(encoding="utf-8"))
    result = dict(schema=SCHEMA + "/restore-test", tested_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  scratch=str(scratch), trees={}, git={}, patches={}, files={})
    for name, t in record["trees"].items():
        z = dest / t["zip"]
        assert sha256(z) == t["zip_sha256"], f"{z} hash changed"
        expect = read_tsv(dest / t["manifest"])
        out = scratch / "t" / name
        with zipfile.ZipFile(z) as zf:
            bad = zf.testzip()
            for info in zf.infolist():
                target = out / info.filename
                os.makedirs(long(target.parent), exist_ok=True)
                with zf.open(info) as src, open(long(target), "wb") as w:
                    shutil.copyfileobj(src, w, CHUNK)
        got = manifest(out)
        result["trees"][name] = dict(files=len(got), expected=len(expect), crc_error=bad, identical=got == expect)
        shutil.rmtree(long(out))
        print(f"restore {name}: {'OK' if got == expect else 'MISMATCH'}", flush=True)
    refs = dict(line.split("\t") for line in (dest / "git" / "refs.tsv").read_text().splitlines())
    for bundle in ("all-refs.bundle", "local-only.bundle"):
        b = dest / "git" / bundle
        git("bundle", "verify", str(b))
        clone = scratch / ("g-" + bundle.split(".")[0])
        git("clone", "--quiet", "--mirror", str(b), str(clone))
        heads = dict(line.split(" ", 1)[::-1] for line in git("for-each-ref", "--format=%(objectname) %(refname)",
                                                             cwd=clone).splitlines())
        wanted = record["git"]["local_only"] if bundle == "local-only.bundle" else [r for r in refs]
        missing = [r for r in wanted if heads.get(r) != refs[r]]
        fsck = subprocess.run(["git", "fsck", "--full"], cwd=clone, capture_output=True, text=True)
        result["git"][bundle] = dict(refs_checked=len(wanted), ref_mismatches=missing, fsck_returncode=fsck.returncode,
                                     unique_commits_present={r: all(subprocess.run(["git", "cat-file", "-e", c], cwd=clone).returncode == 0
                                                                    for c in cs)
                                                             for r, cs in record["git"]["local_only_unique_commits"].items()})
        shutil.rmtree(long(clone), onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
        print(f"restore {bundle}: {'OK' if not missing and fsck.returncode == 0 else 'MISMATCH'}", flush=True)
    for name, p in record["patches"].items():
        got = manifest(dest / "patches" / name)
        result["patches"][name] = dict(identical=got == read_tsv(dest / p["manifest"]), base=p["base"])
    for name, f in record["files"].items():
        result["files"][name] = dict(identical=sha256(dest / "files" / name) == f["sha256"])
    result["all_ok"] = (all(t["identical"] and t["crc_error"] is None for t in result["trees"].values())
                        and all(not g["ref_mismatches"] and g["fsck_returncode"] == 0 and all(g["unique_commits_present"].values())
                                for g in result["git"].values())
                        and all(p["identical"] for p in result["patches"].values())
                        and all(f["identical"] for f in result["files"].values()))
    (dest / "RESTORE-TEST.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"all_ok": result["all_ok"]}))
    return 0 if result["all_ok"] else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--repo", required=True)
    c.add_argument("--dest", required=True)
    c.add_argument("--tree", action="append", default=[], help="name=path (relative to --repo or absolute)")
    c.add_argument("--worktree-patch", action="append", default=[], help="name=worktree path relative to --repo")
    c.add_argument("--file", action="append", default=[], help="name=path")
    v = sub.add_parser("verify")
    v.add_argument("--dest", required=True)
    v.add_argument("--scratch", required=True)
    args = ap.parse_args()
    raise SystemExit(create(args) if args.cmd == "create" else verify(args))


if __name__ == "__main__":
    main()
