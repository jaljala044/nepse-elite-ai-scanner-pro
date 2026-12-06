"""Fail-closed filesystem preparation for private SQLite stores.

Private watchlist and portfolio databases contain personal financial data. The
database file must never be group/world readable, and its parent directory
should be reachable only by the service account. A parent directory that the
process does not own (for example an externally managed volume mounted at
/srv/private) must not break the service: the file itself is still forced to
0600, which keeps the contents private even when the directory mode is broader.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

PRIVATE_FILE_MODE = 0o600
PRIVATE_DIRECTORY_MODE = 0o700
SQLITE_SIDECAR_SUFFIXES = ("-journal", "-wal", "-shm")


def _owned_by_service(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()


def prepare_directory(path: Path) -> None:
    """Create the parent directory private, tightening it only when we own it."""
    path.mkdir(parents=True, exist_ok=True, mode=PRIVATE_DIRECTORY_MODE)
    if _owned_by_service(path):
        os.chmod(path, PRIVATE_DIRECTORY_MODE)


def secure_database_file(path: Path) -> None:
    """Create or harden the database file itself; never follow a symlink."""
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, PRIVATE_FILE_MODE)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("private database path must be a regular file")
        os.fchmod(descriptor, PRIVATE_FILE_MODE)
    finally:
        os.close(descriptor)


def secure_sidecars(path: Path) -> None:
    """Harden SQLite journal/WAL/SHM files that exist beside the database."""
    for suffix in SQLITE_SIDECAR_SUFFIXES:
        sidecar = path.with_name(path.name + suffix)
        try:
            os.chmod(sidecar, PRIVATE_FILE_MODE)
        except FileNotFoundError:
            continue
        except OSError:
            # A sidecar we cannot harden must not silently remain readable.
            raise


def prepare_private_sqlite(path: Path) -> Path:
    """Apply the full private-file contract and return the usable path."""
    prepare_directory(path.parent)
    secure_database_file(path)
    secure_sidecars(path)
    return path
