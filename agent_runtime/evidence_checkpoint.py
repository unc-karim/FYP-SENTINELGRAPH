"""Independently retained checkpoints for native runtime evidence."""

from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from event_normalization.normalization import load_records, strict_json
from outcome_verification.runtime import LEDGER_NAME, TRACE_NAME


MANIFEST_NAME = "experiment.json"
SCHEMA = "sg-runtime-evidence-checkpoint/0.1"
RUN_FILES = (TRACE_NAME, LEDGER_NAME, "run_metadata.json", "result.json")
RUN_DIRECTORY = r"run_[a-f0-9-]{36}"
FILE_NAME = re.compile(
    rf"(?:experiment\.json|{RUN_DIRECTORY}/(?:events\.jsonl|outcome_ledger\.jsonl|run_metadata\.json|result\.json"
    r"|artifacts/(?:input|output)/[a-f0-9-]{36}\.json))"
)


class EvidenceIntegrityError(ValueError):
    """The capture cannot be authenticated against the operator's checkpoint."""


def _digest_string(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _external_path(root, path):
    path = Path(path).resolve()
    if path.is_relative_to(root):
        raise EvidenceIntegrityError("the trusted checkpoint must be outside the experiment bundle")
    return path


def _object(path):
    try:
        value = strict_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise EvidenceIntegrityError(f"cannot read {path.name}") from error
    if not isinstance(value, dict):
        raise EvidenceIntegrityError(f"expected a JSON object in {path.name}")
    return value


def _stage_files(root, files, destination):
    for relative, expected in files.items():
        source = root / relative
        try:
            if source.resolve() != source or not source.is_file():
                raise EvidenceIntegrityError(f"missing or redirected evidence: {relative}")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            state = sha256()
            with source.open("rb") as stream, target.open("xb") as copy:
                for block in iter(lambda: stream.read(128 * 1024), b""):
                    state.update(block)
                    copy.write(block)
        except (OSError, RuntimeError) as error:
            raise EvidenceIntegrityError(f"cannot read evidence: {relative}") from error
        if state.hexdigest() != expected:
            raise EvidenceIntegrityError(f"evidence differs from the runtime checkpoint: {relative}")


@contextmanager
def _checked_snapshot(root, files):
    with TemporaryDirectory(prefix="sg-replay-") as directory:
        snapshot = Path(directory)
        _stage_files(root, files, snapshot)
        yield snapshot


def _verify_complete_capture(root, files):
    manifest = _object(root / MANIFEST_NAME)
    sessions = manifest.get("sessions")
    if (manifest.get("schema_version") != "sg-runtime-experiment-result/0.1"
            or not isinstance(sessions, list) or not sessions):
        raise EvidenceIntegrityError("the checkpoint must cover a native experiment with sessions")
    folders = set()
    for session in sessions:
        if not isinstance(session, dict) or session.get("status") != "success":
            raise EvidenceIntegrityError("an incomplete session has no verified checkpoint")
        folder = session.get("run_dir")
        if (not isinstance(folder, str) or re.fullmatch(RUN_DIRECTORY, folder) is None
                or folder != f"run_{session.get('run_id')}" or folder in folders
                or any(f"{folder}/{name}" not in files for name in RUN_FILES)):
            raise EvidenceIntegrityError("checkpoint membership differs from the session manifest")
        folders.add(folder)
        ledger, _ = load_records(root / folder / LEDGER_NAME)
        events, _ = load_records(root / folder / TRACE_NAME)
        end = ledger[-1] if ledger else {}
        last = events[-1] if events else {}
        if (end.get("type") != "closure" or end.get("pending_actions") != 0 or end.get("scheduled_actions") != 0
                or last.get("event_type") != "run_completed" or last.get("status") != "success"
                or (end.get("source") or {}).get("event_id") != last.get("event_id")):
            raise EvidenceIntegrityError(f"session has no complete runtime closure: {folder}")
        for event in events:
            for field in ("input_reference", "output_reference"):
                reference = event.get(field)
                if reference is not None and f"{folder}/{reference}" not in files:
                    raise EvidenceIntegrityError(f"session references an unrecorded artifact: {folder}")
    if folders != {name.split("/", 1)[0] for name in files if name != MANIFEST_NAME}:
        raise EvidenceIntegrityError("checkpoint membership differs from the session manifest")


class EvidenceCapture:
    """Accumulate expected file digests directly from successful runtime writes."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self._digests = {}

    def record_write(self, path: Path, contents: str, append: bool):
        relative = path.absolute().relative_to(self.root).as_posix()
        if FILE_NAME.fullmatch(relative) is None:
            raise EvidenceIntegrityError(f"unsupported runtime evidence path: {relative}")
        if not append or relative not in self._digests:
            self._digests[relative] = sha256()
        self._digests[relative].update(contents.encode("utf-8"))

    def _file_digests(self):
        return {name: state.hexdigest() for name, state in sorted(self._digests.items())}

    def snapshot(self):
        return _checked_snapshot(self.root, self._file_digests())

    def publish(self, path: Path, approved_policy_sha256: str):
        path = _external_path(self.root, path)
        files = self._file_digests()
        with _checked_snapshot(self.root, files) as snapshot:
            _verify_complete_capture(snapshot, files)
        contents = {"schema_version": SCHEMA, "approved_policy_sha256": approved_policy_sha256, "files": files}
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = path.open("x", encoding="utf-8", newline="\n")
        try:
            with stream:
                json.dump(contents, stream, indent=2, allow_nan=False)
                stream.write("\n")
        except BaseException:
            path.unlink(missing_ok=True)
            raise


@contextmanager
def verified_capture(root: Path, checkpoint_path: Path):
    """Stage and authenticate the exact bytes that the verifier will read."""
    root = Path(root).resolve()
    checkpoint = _object(_external_path(root, checkpoint_path))
    files = checkpoint.get("files")
    approved = checkpoint.get("approved_policy_sha256")
    if (checkpoint.get("schema_version") != SCHEMA or not _digest_string(approved)
            or not isinstance(files, dict) or MANIFEST_NAME not in files
            or any(FILE_NAME.fullmatch(name) is None or not _digest_string(digest) for name, digest in files.items())):
        raise EvidenceIntegrityError("invalid runtime evidence checkpoint")
    with _checked_snapshot(root, files) as snapshot:
        _verify_complete_capture(snapshot, files)
        yield snapshot, approved
