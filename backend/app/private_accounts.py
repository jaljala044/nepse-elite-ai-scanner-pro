"""Private account records for a trusted reverse proxy authenticated deployment.
No self-issued user identifiers are accepted. Proxy must strip incoming identity headers."""
import os
import hmac
import sqlite3
import json
import re
from pathlib import Path
from fastapi import HTTPException, Request

from .private_paths import (
    PrivatePathError,
    assert_private_directory_boundary,
    assert_private_file_identity,
    close_connection,
    connect_guard,
    prepare_private_sqlite,
    private_file_identity,
    private_store_session_guard,
    secure_sidecars,
    verify_private_sqlite,
)

def _exactly_one_header(request: Request, name: str) -> str:
    """Return a single raw header value, refusing duplicates or lists.

    A trusted proxy strips client copies before injecting its own. If a
    duplicate still arrives (misconfigured proxy, smuggling attempt, comma
    joined list), the identity is ambiguous: taking the first value could
    authenticate whichever copy the attacker placed there, so the request is
    refused instead of guessed at.
    """
    values = request.headers.getlist(name)
    if len(values) != 1:
        raise HTTPException(401, "Authentication required")
    value = values[0]
    if not value or "," in value or value != value.strip():
        raise HTTPException(401, "Authentication required")
    return value


def principal(request: Request):
    secret=os.getenv("NEPSE_PROXY_SECRET","")
    provided=_exactly_one_header(request, "x-nepse-proxy-secret")
    subject=_exactly_one_header(request, "x-nepse-subject")
    if len(secret)<32 or not hmac.compare_digest(secret.encode(),provided.encode()):
        raise HTTPException(401,"Authentication required")
    if not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,200}",subject):
        raise HTTPException(401,"Verified subject required")
    return subject

def _connect(path=None, *, session_identity=None):
    # Watchlists are private account data: force 0600 on the database, tighten
    # the parent directory only when we own it, and harden SQLite sidecars.
    path = prepare_private_sqlite(
        path if path is not None else Path(os.getenv("NEPSE_PRIVATE_DB", "private/accounts.sqlite3")),
        create=session_identity is None,
    )
    # Close the prepare-to-connect gap: a swapped or symlinked replacement is
    # refused here instead of being followed by sqlite3.connect.
    verify_private_sqlite(path)
    identity = private_file_identity(path)
    if session_identity is not None and identity[:2] != session_identity[:2]:
        raise PrivatePathError(f"private database was replaced after verification: {path}")
    # SQLite now holds its own descriptor to whatever the path resolved to.
    # Compare that resolution with the verified inode before any statement;
    # a substitution is closed unused so no private row reaches the target.
    with connect_guard() as descriptors:
        if descriptors is None:
            raise PrivatePathError("cannot verify SQLite handle identity on this platform")
        if session_identity is not None:
            assert_private_file_identity(path, session_identity)
        c=sqlite3.connect(path)
        try:
            # Never execute a PRAGMA before descriptor attribution: even a
            # schema read can replay a hot rollback journal. If connect has not
            # exposed a new descriptor for the pinned inode, fail closed.
            # The private directory is the isolation boundary; re-check it
            # after connect so a directory that became shared during the
            # connect window is refused before any statement runs.
            assert_private_directory_boundary(path)
            assert_private_file_identity(path, identity,
                                         fds_before=descriptors)
        except Exception:
            c.close()
            raise
    try:
        c.execute("CREATE TABLE IF NOT EXISTS watchlists (owner TEXT NOT NULL, symbol TEXT NOT NULL, PRIMARY KEY(owner,symbol))")
        secure_sidecars(path)
    except BaseException:
        close_connection(c)
        raise
    return c

def watchlist(owner):
    # sqlite3 connections commit on context exit but never close, so an
    # unclosed handle per request leaks descriptors until the process exhausts
    # them. Always release the connection explicitly.
    path = Path(os.getenv("NEPSE_PRIVATE_DB", "private/accounts.sqlite3"))
    with private_store_session_guard(path) as (path, identity):
        c = _connect(path, session_identity=identity)
        try:
            with c:
                return [r[0] for r in c.execute("SELECT symbol FROM watchlists WHERE owner=? ORDER BY symbol",(owner,))]
        finally:
            close_connection(c)

def set_watchlist(owner,symbols):
    if len(symbols)>300 or any(not isinstance(s,str) or not re.fullmatch(r"[A-Z0-9]{1,20}",s) for s in symbols):
        raise ValueError("Invalid watchlist")
    path = Path(os.getenv("NEPSE_PRIVATE_DB", "private/accounts.sqlite3"))
    normalized = sorted(set(symbols))
    with private_store_session_guard(path) as (path, identity):
        c = _connect(path, session_identity=identity)
        try:
            with c:
                c.execute("DELETE FROM watchlists WHERE owner=?",(owner,))
                c.executemany("INSERT INTO watchlists VALUES (?,?)",
                              [(owner, symbol) for symbol in normalized])
        finally:
            close_connection(c)
    # Return the exact committed payload. A second open would introduce a new
    # failure after a successful write (e.g. a directory permission change).
    return normalized
