"""Private account records for a trusted reverse proxy authenticated deployment.
No self-issued user identifiers are accepted. Proxy must strip incoming identity headers."""
import os
import hashlib
import hmac
import sqlite3
import json
import re
from pathlib import Path
from fastapi import HTTPException, Request


def principal(request: Request):
    secret = os.getenv("NEPSE_PROXY_SECRET", "")
    provided = request.headers.get("x-nepse-proxy-secret", "")
    subject = request.headers.get("x-nepse-subject", "")
    if len(secret) < 32 or not hmac.compare_digest(secret.encode(), provided.encode()):
        raise HTTPException(401, "Authentication required")
    if not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,200}", subject):
        raise HTTPException(401, "Verified subject required")
    return subject


def owner_fingerprint(owner):
    """Opaque stable browser-binding token for one authenticated account."""
    secret = os.getenv("NEPSE_PROXY_SECRET", "").encode()
    if len(secret) < 32:
        raise HTTPException(401, "Authentication required")
    return hmac.new(secret, b"chart-preferences-owner:" + owner.encode(), hashlib.sha256).hexdigest()


def _connect():
    path = Path(os.getenv("NEPSE_PRIVATE_DB", "private/accounts.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Watchlists are private account data. Tighten both the directory and
    # database file before SQLite opens them, and refuse symlink redirection.
    os.chmod(path.parent, 0o700)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE IF NOT EXISTS watchlists ("
        "owner TEXT NOT NULL, symbol TEXT NOT NULL, PRIMARY KEY(owner,symbol))"
    )
    return con


def watchlist(owner):
    with _connect() as con:
        return [row[0] for row in con.execute(
            "SELECT symbol FROM watchlists WHERE owner=? ORDER BY symbol", (owner,)
        )]


def set_watchlist(owner, symbols):
    if len(symbols) > 300 or any(
        not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9]{1,20}", symbol)
        for symbol in symbols
    ):
        raise ValueError("Invalid watchlist")
    with _connect() as con:
        con.execute("DELETE FROM watchlists WHERE owner=?", (owner,))
        con.executemany(
            "INSERT INTO watchlists VALUES (?,?)",
            [(owner, symbol) for symbol in sorted(set(symbols))],
        )
    return watchlist(owner)
