"""Create-only writers for raw evidence captures.

Existing capture artifacts are immutable: reruns must use a fresh output directory.
"""
from __future__ import annotations

import os
from pathlib import Path
from collections.abc import Iterable


def ensure_new_paths(paths: Iterable[Path]) -> None:
    existing = [str(path) for path in paths if path.exists() or path.is_symlink()]
    if existing:
        raise FileExistsError("refusing to overwrite existing capture artifacts: " + ", ".join(existing))


def write_new_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise
    dir_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def write_new_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    write_new_bytes(Path(path), text.encode(encoding))
