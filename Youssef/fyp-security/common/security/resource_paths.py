"""Read a bounded regular fixture under the configured repository boundary."""

import stat
from pathlib import Path

from common.config.settings import ROOT


def read_fixture(path: Path, *, max_bytes: int = 8192) -> str:
    if not path.absolute().is_relative_to(ROOT):
        raise ValueError("Fixture must be inside the repository")
    current = ROOT
    for part in ("", *path.relative_to(ROOT).parts):
        current = current / part
        info = current.lstat()
        if current.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked or reparse-point fixtures are not accepted")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(ROOT) or not resolved.is_file() or resolved.stat().st_nlink != 1:
        raise ValueError("Fixture must be a regular unlinked repository file")
    with resolved.open("rb") as stream:
        value = stream.read(max_bytes + 1)
    if len(value) > max_bytes:
        raise ValueError("Fixture exceeds the size limit")
    return value.decode("utf-8")
