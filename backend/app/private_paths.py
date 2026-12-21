"""Fail-closed filesystem preparation for private SQLite stores.

Private watchlist and portfolio databases contain personal financial data. The
database file must never be group/world readable, and its parent directory must
not expose it to other accounts. Three rules keep that contract honest:

* a path that passes through a symbolic link is rejected instead of followed,
  so a link cannot redirect the store into a directory with broader access;
* a directory the service created is set to 0700 (``mkdir`` mode is filtered by
  the umask, so the mode is applied explicitly);
* a pre-existing shared directory is never silently tightened. Changing another
  workflow's 0755 directory to 0700 breaks group access without warning, so an
  unsafe shared parent is refused unless the operator accepts it explicitly
  with ``NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT=1``.

The explicit opt-in is the supported way to run the store on an externally
managed volume: the directory keeps its existing mode and the database file is
still forced to 0600, which keeps the contents private.
"""
from __future__ import annotations

import errno
import os
import stat
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

PRIVATE_FILE_MODE = 0o600
PRIVATE_DIRECTORY_MODE = 0o700
SQLITE_SIDECAR_SUFFIXES = ("-journal", "-wal", "-shm")
ALLOW_SHARED_PARENT_ENV = "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT"
# Any group or world bit: shared directories are rejected rather than repaired.
_UNSAFE_DIRECTORY_BITS = 0o077
_OPEN_FLAGS = getattr(os, "O_CLOEXEC", 0)
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)


class PrivateFileIdentity(NamedTuple):
    """Identity of the file that passed verification."""

    device: int
    inode: int
    ctime_ns: int
    link_count: int


# Serializes only the descriptor snapshot -> SQLite connect -> verify
# window and guarded connection closure. Never hold this lock while application
# code uses a connection: independent private stores must remain concurrent.
_CONNECT_LOCK = threading.RLock()


@dataclass
class _StoreSession:
    lock: threading.RLock = field(default_factory=threading.RLock)
    users: int = 0
    paths: set[Path] = field(default_factory=set)


_STORE_SESSION_LOCKS: dict[tuple[int, int], _StoreSession] = {}
_STORE_SESSION_PATHS: dict[Path, tuple[int, int]] = {}
_STORE_SESSION_LOCKS_GUARD = threading.Lock()


@contextmanager
def private_store_session_guard(path: Path, *, allow_create: bool = True):
    """Hold the verified inode's session lock through SQLite close."""
    absolute = _absolute_private_path(path)
    _reject_symlinked_ancestors(absolute)
    _audit_ancestors(absolute)
    # The registry mutex covers first creation only. Do not open a verification
    # descriptor to an existing database until we own its session lock.
    with _STORE_SESSION_LOCKS_GUARD:
        info = _lstat(absolute)
        bound = _STORE_SESSION_PATHS.get(absolute)
        if bound is not None and (info is None or bound != (info.st_dev, info.st_ino)):
            # A replacement must not start a second session using the same
            # pathname-based journal while the old inode remains in use.
            raise PrivatePathError(f"private database path replaced during a session: {absolute}")
        if info is None:
            if not allow_create:
                raise PrivatePathError(f"verified private database disappeared: {absolute}")
            prepare_directory(absolute.parent)
            assert_private_directory_boundary(absolute)
            try:
                secure_database_file(absolute, create_exclusive=True)
            except FileExistsError:
                # A separate process won the create. Pin the resulting inode.
                pass
            info = os.lstat(absolute)
        _assert_database_stat(absolute, info)
        identity = PrivateFileIdentity(
            info.st_dev, info.st_ino, info.st_ctime_ns, info.st_nlink)
        key = (identity.device, identity.inode)
        if key not in _STORE_SESSION_LOCKS:
            _STORE_SESSION_LOCKS[key] = _StoreSession()
        entry = _STORE_SESSION_LOCKS[key]
        entry.users += 1
        entry.paths.add(absolute)
        _STORE_SESSION_PATHS[absolute] = key
    try:
        with entry.lock:
            assert_private_directory_boundary(absolute)
            assert_private_file_identity(absolute, identity)
            yield absolute, identity
    finally:
        with _STORE_SESSION_LOCKS_GUARD:
            entry.users -= 1
            if entry.users == 0:
                for registered_path in entry.paths:
                    del _STORE_SESSION_PATHS[registered_path]
                del _STORE_SESSION_LOCKS[key]


def _regular_descriptor_identities():
    """Map this process's regular-file descriptors to (device, inode).

    ``/proc/self/fd`` lists Linux descriptors and ``/dev/fd`` is the
    portable fallback. Stat the open descriptor itself because a table
    entry may describe a device node on macOS.

    Returns ``None`` on a platform that exposes neither table; the caller then
    relies on the verified inode plus the private-directory boundary.
    """
    for table in ("/proc/self/fd", "/dev/fd"):
        try:
            names = os.listdir(table)
        except OSError:
            continue
        found = {}
        for name in names:
            try:
                descriptor = int(name)
            except ValueError:
                continue
            try:
                info = os.fstat(descriptor)
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                found[descriptor] = (info.st_dev, info.st_ino)
        return found
    return None


@contextmanager
def connect_guard():
    """Hold the connect lock and yield the pre-connect descriptor snapshot."""
    with _CONNECT_LOCK:
        yield _regular_descriptor_identities()


def close_connection(connection) -> None:
    """Close a private SQLite handle under the connect lock.

    Descriptor attribution compares a snapshot taken inside the lock with the
    table read after ``connect``. If another request could close a handle to
    the verified database during that window, its descriptor number could be
    reused by this connection, making a correct connection look unattributed.
    Closing under the same lock removes that false refusal without weakening
    the check. Always release private handles through this helper, never with a
    bare ``close()`` from request code.
    """
    with _CONNECT_LOCK:
        connection.close()


class PrivatePathError(OSError):
    """Raised when a private store path would leak data or silently change sharing."""


def _allow_shared_parent() -> bool:
    return os.getenv(ALLOW_SHARED_PARENT_ENV, "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def _absolute_private_path(path: Path) -> Path:
    """Reject ambiguous traversal before abspath can erase its components."""
    raw = Path(path)
    if ".." in raw.parts:
        raise PrivatePathError(f"private store path must not contain '..': {raw}")
    return Path(os.path.abspath(raw))


def _lstat(path: Path):
    try:
        return os.lstat(path)
    except FileNotFoundError:
        return None


def _reject_symlinked_ancestors(path: Path) -> None:
    """Refuse a store path reached through any symbolic link."""
    for directory in path.parents:
        info = _lstat(directory)
        if info is not None and stat.S_ISLNK(info.st_mode):
            raise PrivatePathError(
                f"private store path must not pass through a symbolic link: {directory}"
            )


def _audit_ancestors(path: Path) -> None:
    """Validate every directory above the store, not just its parent.

    A group/world-writable ancestor without the sticky bit lets another
    account rename the whole parent chain (directory substitution), which no
    file-level check can detect: the service would create and use a brand new
    store inside an attacker-chosen directory. Sticky directories such as
    ``/tmp`` (1777) are safe because entry renames are restricted to owners.
    Symbolic links anywhere in the chain are refused rather than followed.
    """
    for directory in path.parents:
        info = _lstat(directory)
        if info is None:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise PrivatePathError(
                f"private store path must not pass through a symbolic link: {directory}"
            )
        if not stat.S_ISDIR(info.st_mode):
            raise PrivatePathError(
                f"private store ancestor is not a directory: {directory}"
            )
        mode = stat.S_IMODE(info.st_mode)
        if mode & 0o022 and not info.st_mode & stat.S_ISVTX:
            raise PrivatePathError(
                f"private store ancestor {directory} is writable by other "
                f"accounts (mode {oct(mode)}) without the sticky bit; the "
                "directory itself could be replaced. Run chmod +t on it, or "
                "place the store below a private directory."
            )


def _require_directory(path: Path) -> os.stat_result:
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise PrivatePathError(f"private store parent is not a real directory: {path}")
    return info


def _create_private_directory(path: Path) -> bool:
    """Create missing levels at 0700; return True when the target was created."""
    target_existed = _lstat(path) is not None
    missing: list[Path] = []
    current = path
    while _lstat(current) is None:
        missing.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    for directory in reversed(missing):
        try:
            os.mkdir(directory, PRIVATE_DIRECTORY_MODE)
        except FileExistsError:
            pass
    for directory in missing:
        info = _require_directory(directory)
        # mkdir(0o700) is masked by the process umask; make the level explicit.
        if info.st_uid == os.geteuid():
            os.chmod(directory, PRIVATE_DIRECTORY_MODE)
    return not target_existed


def _enforce_directory_mode(path: Path, created: bool) -> None:
    info = _require_directory(path)
    if info.st_uid != os.geteuid() and not _allow_shared_parent():
        # A directory owned by another account can be renamed by its owner at
        # any time, so the file inside it cannot be protected. Externally
        # managed volumes are the documented opt-in exception above.
        raise PrivatePathError(
            f"private store directory {path} is not owned by the service "
            "account; refusing to store private data there"
        )
    if created:
        if stat.S_IMODE(info.st_mode) != PRIVATE_DIRECTORY_MODE and info.st_uid == os.geteuid():
            os.chmod(path, PRIVATE_DIRECTORY_MODE)
        return
    mode = stat.S_IMODE(info.st_mode)
    if not mode & _UNSAFE_DIRECTORY_BITS:
        return
    if _allow_shared_parent():
        # An explicitly accepted external volume keeps its mode, but another
        # account must not be able to rename our database out of the way. A
        # group/world-writable directory without the sticky bit lets any
        # writer substitute the file between verification and connect, so it
        # is refused; ``chmod +t`` fixes it without changing ownership.
        if mode & 0o022 and not info.st_mode & stat.S_ISVTX:
            raise PrivatePathError(
                f"private store directory {path} is writable by other accounts "
                f"(mode {oct(mode)}) without the sticky bit; path substitution "
                "cannot be prevented. Run chmod +t on it, or use a private "
                "directory."
            )
        return
    raise PrivatePathError(
        f"private store directory {path} is shared (mode {oct(mode)}); refusing to "
        f"change a shared directory silently. Set {ALLOW_SHARED_PARENT_ENV}=1 to "
        "accept the existing mode (the database file is still forced to 0600)."
    )


def prepare_directory(path: Path) -> None:
    """Create the parent directory private, or validate an existing one."""
    created = _create_private_directory(path)
    _enforce_directory_mode(path, created)


def assert_private_directory_boundary(path: Path) -> None:
    """Re-assert the isolation boundary that protects the store entry.

    This is the reliable boundary, not a heuristic: while the parent
    directory is owned by the service account and grants no group/world
    access, no other account can create, rename, replace or unlink an entry
    inside it. Directory substitution through a writable, non-sticky ancestor
    is refused separately by :func:`_audit_ancestors`.

    It is called both before SQLite resolves the path and again after
    ``sqlite3.connect``. A post-connect pass proves the boundary held for the
    whole connect window on every POSIX platform, including macOS where the
    descriptor table is not verified here. A same-UID process is inside this
    boundary by definition (it can read the 0600 file directly), so this does
    not claim protection from the service account's own processes.

    An externally managed volume accepted with
    ``NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT=1`` keeps its mode, but may not be
    writable by other accounts without the sticky bit, because then another
    account could substitute the entry.
    """
    absolute = _absolute_private_path(path)
    _audit_ancestors(absolute)
    info = _require_directory(absolute.parent)
    mode = stat.S_IMODE(info.st_mode)
    if info.st_uid != os.geteuid() and not _allow_shared_parent():
        raise PrivatePathError(
            f"private store directory {absolute.parent} is not owned by the "
            "service account; refusing to store private data there"
        )
    if not mode & _UNSAFE_DIRECTORY_BITS:
        return
    if not _allow_shared_parent():
        raise PrivatePathError(
            f"private store directory {absolute.parent} is shared "
            f"(mode {oct(mode)}); refusing to use it for private data"
        )
    if mode & 0o022 and not info.st_mode & stat.S_ISVTX:
        raise PrivatePathError(
            f"private store directory {absolute.parent} is writable by other "
            f"accounts (mode {oct(mode)}) without the sticky bit; the store "
            "entry could be substituted"
        )


# ``dir_fd`` relative opens narrow the window between the ancestor
# symlink check and the file open: even if the parent is swapped for a link
# after the check, the file is created in the directory that was already
# opened (the final component is still opened with O_NOFOLLOW).
_DIR_FD_SUPPORTED = os.open in os.supports_dir_fd


def _open_parent_directory(path: Path) -> int | None:
    """Open the parent directory without following a final symlink."""
    if not _DIR_FD_SUPPORTED:
        return None
    try:
        return os.open(
            path.parent,
            os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | _NOFOLLOW | _OPEN_FLAGS,
        )
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise PrivatePathError(
                f"private store parent is not a real directory: {path.parent}"
            ) from exc
        raise


def secure_database_file(path: Path, *, create_exclusive: bool = False, create: bool = True) -> None:
    """Create or harden the database file itself; never follow a symlink."""
    flags = os.O_RDWR | _NOFOLLOW | _OPEN_FLAGS | _NONBLOCK
    if create:
        flags |= os.O_CREAT
    if create_exclusive:
        flags |= os.O_EXCL
    parent_fd = _open_parent_directory(path)
    try:
        try:
            if parent_fd is None:
                descriptor = os.open(path, flags, PRIVATE_FILE_MODE)
            else:
                descriptor = os.open(path.name, flags, PRIVATE_FILE_MODE,
                                     dir_fd=parent_fd)
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                raise PrivatePathError(
                    f"refusing symbolic link at the private database path: {path}"
                ) from exc
            raise
        try:
            info = os.fstat(descriptor)
            _assert_database_stat(path, info)
            os.fchmod(descriptor, PRIVATE_FILE_MODE)
        finally:
            os.close(descriptor)
    finally:
        if parent_fd is not None:
            os.close(parent_fd)


def _secure_sidecar(sidecar: Path) -> None:
    try:
        descriptor = os.open(sidecar, os.O_RDONLY | _NOFOLLOW | _OPEN_FLAGS | _NONBLOCK)
    except FileNotFoundError:
        return
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise PrivatePathError(
                f"refusing symbolic link beside a private database: {sidecar}"
            ) from exc
        raise
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise PrivatePathError(
                f"SQLite sidecar beside a private database is not a regular file: {sidecar}"
            )
        if info.st_uid != os.geteuid():
            raise PrivatePathError(
                f"SQLite sidecar must be owned by the service account: {sidecar}"
            )
        # SQLite may unlink a journal between open and fstat.
        if info.st_nlink == 0:
            return
        if info.st_nlink != 1:
            raise PrivatePathError(f"SQLite sidecar must have exactly one hard link: {sidecar}")
        os.fchmod(descriptor, PRIVATE_FILE_MODE)
    finally:
        os.close(descriptor)


def secure_sidecars(path: Path) -> None:
    """Harden SQLite journal/WAL/SHM files that exist beside the database."""
    for suffix in SQLITE_SIDECAR_SUFFIXES:
        _secure_sidecar(path.with_name(path.name + suffix))


def _assert_database_stat(path: Path, info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise PrivatePathError(f"private database path must be a regular file: {path}")
    if info.st_uid != os.geteuid():
        raise PrivatePathError(f"private database file must be owned by the service account: {path}")
    if info.st_nlink != 1:
        raise PrivatePathError(f"private database must have exactly one hard link: {path}")


def private_file_identity(path: Path) -> PrivateFileIdentity:
    """Return ``(st_dev, st_ino)`` of the verified database without following
    a final symlink. The caller re-checks this identity after SQLite has
    opened the path and before it executes any statement."""
    absolute = _absolute_private_path(path)
    _reject_symlinked_ancestors(absolute)
    parent_fd = _open_parent_directory(absolute)
    try:
        try:
            flags = os.O_RDONLY | _NOFOLLOW | _OPEN_FLAGS | _NONBLOCK
            descriptor = (os.open(absolute, flags) if parent_fd is None
                          else os.open(absolute.name, flags, dir_fd=parent_fd))
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                raise PrivatePathError(
                    f"refusing symbolic link at the private database path: {absolute}"
                ) from exc
            raise
        try:
            info = os.fstat(descriptor)
            _assert_database_stat(absolute, info)
            return PrivateFileIdentity(
                info.st_dev, info.st_ino, info.st_ctime_ns, info.st_nlink)
        finally:
            os.close(descriptor)
    finally:
        if parent_fd is not None:
            os.close(parent_fd)


def assert_private_file_identity(path: Path, identity: PrivateFileIdentity,
                                 *, fds_before=None) -> None:
    """Refuse a database replaced after verification but before first use.

    Called after ``sqlite3.connect`` and before any statement. ``lstat`` does
    not follow a substituted symlink; a different device/inode means the
    connection is not the verified file, so the caller closes it unused.

    The pathname check alone misses the swap-and-restore sequence (connect
    opens B, the attacker renames A back, ``lstat`` sees the original inode).
    When the platform exposes a descriptor table, the connection must also
    hold a *newly opened* descriptor whose device/inode is the verified one;
    a connection that opened B has no such descriptor and is refused. If a
    descriptor snapshot was supplied, an unavailable second snapshot also
    fails closed. Calls without a snapshot perform pathname-only checks.
    """
    absolute = _absolute_private_path(path)
    # A replaced *parent* can redirect the final path while the leaf inode
    # still matches (rename the directory, leave a symlink in its place).
    _audit_ancestors(absolute)
    try:
        info = os.lstat(absolute)
    except FileNotFoundError as exc:
        raise PrivatePathError(
            f"private database disappeared after verification: {absolute}") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise PrivatePathError(
            f"private database was replaced after verification: {absolute}")
    if (info.st_dev, info.st_ino) != (identity.device, identity.inode):
        raise PrivatePathError(
            f"private database was replaced after verification: {absolute}")
    _assert_database_stat(absolute, info)
    if fds_before is not None:
        observed = _regular_descriptor_identities()
        if observed is None:
            raise PrivatePathError("SQLite post-connect descriptor attribution unavailable")
        else:
            expected = (identity.device, identity.inode)
            # Every application database connection takes ``_CONNECT_LOCK``
            # for snapshot -> connect -> this check, so a descriptor that
            # shows the verified identity now and did not show it at snapshot
            # time is this connection's handle to the verified file. A number
            # reused from a different file counts as well (its previous
            # identity differs). The A->B->A swap leaves the connection
            # holding B, so no descriptor can be attributed to A and the
            # connection is refused before any statement runs. This is
            # unconditional: a growing table is no longer accepted as proof.
            attributed = any(
                value == expected and fds_before.get(descriptor) != expected
                for descriptor, value in observed.items()
            )
            if not attributed:
                # Cross-check: a net increase in handles to the verified file
                # is also evidence, and covers a platform whose descriptor
                # table reports handles differently. A substitution can never
                # increase the count of handles to A.
                before = sum(1 for value in fds_before.values() if value == expected)
                after = sum(1 for value in observed.values() if value == expected)
                attributed = after > before
            if not attributed:
                raise PrivatePathError(
                    "SQLite did not open the verified database after "
                    f"verification: {absolute}")


def verify_private_sqlite(path: Path) -> Path:
    """Re-assert the private-file contract immediately before SQLite opens it.

    ``prepare_private_sqlite`` returns a path, and SQLite opens it by name
    later. That gap lets a same-account process replace the file (for example
    with a symlink) between preparation and connection. Re-opening with
    ``O_NOFOLLOW`` and re-checking the inode here refuses the replacement; the
    remaining interval is microsecond-scale and documented as residual.
    """
    absolute = _absolute_private_path(path)
    _reject_symlinked_ancestors(absolute)
    parent_fd = _open_parent_directory(absolute)
    try:
        try:
            flags = os.O_RDONLY | _NOFOLLOW | _OPEN_FLAGS | _NONBLOCK
            if parent_fd is None:
                descriptor = os.open(absolute, flags)
            else:
                descriptor = os.open(absolute.name, flags, dir_fd=parent_fd)
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                raise PrivatePathError(
                    f"refusing symbolic link at the private database path: {absolute}"
                ) from exc
            raise
        try:
            info = os.fstat(descriptor)
            _assert_database_stat(absolute, info)
        finally:
            os.close(descriptor)
    finally:
        if parent_fd is not None:
            os.close(parent_fd)
    return absolute


def prepare_private_sqlite(path: Path, *, create: bool = True) -> Path:
    """Apply the private-file contract; guarded sessions can require an existing inode."""

    path = Path(path)
    absolute = _absolute_private_path(path)
    _reject_symlinked_ancestors(absolute)
    _audit_ancestors(absolute)
    prepare_directory(absolute.parent)
    if not create and _lstat(absolute) is None:
        raise PrivatePathError(f"verified private database disappeared: {absolute}")
    # The directory contract is the enforceable boundary; verify it after the
    # directory was created/validated and again after connect.
    assert_private_directory_boundary(absolute)
    secure_database_file(absolute, create=create)
    secure_sidecars(absolute)
    return absolute
