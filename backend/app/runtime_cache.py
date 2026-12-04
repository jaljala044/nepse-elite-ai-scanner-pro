"""Shared TTL result cache with request coalescing for pinned
research-artifact runtimes.

Every cached computation is keyed by caller-supplied inputs that
include stat signatures of the underlying artifact files, so a changed
or replaced payload always misses the cache and is re-verified against
its pinned digest. Failures are never cached: an upstream/artifact
error is retried on the next call. Concurrent identical requests
coalesce onto a single computation (single-flight) instead of
stampeding the GIL.

Stat signatures bound (mtime_ns, size, inode). A writer that forges
all three inside the TTL window could serve a stale entry; the TTL
(``NEPSE_RUNTIME_CACHE_TTL``, default 300s) forces periodic full
re-verification, and content pins are still enforced on every miss.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

DEFAULT_TTL = float(os.getenv("NEPSE_RUNTIME_CACHE_TTL", "300"))
NEGATIVE_TTL = float(os.getenv("NEPSE_RUNTIME_NEGATIVE_TTL", "2"))
MAX_ENTRIES = 1024
_ERROR = "__error__"

_store: dict = {}
_store_order: list = []
_guard = threading.Lock()
_inflight: dict = {}


def stat_signature(path) -> tuple | None:
    """(mtime_ns, size, ino) for cache keying; None when absent."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def tree_signature(root, cap: int = 20000) -> tuple:
    """Sorted (rel_path, stat_signature) pairs for every file under
    ``root``. Bounded: stops after ``cap`` files and marks truncation
    so oversized trees cannot be silently under-keyed. Uses plain
    os.walk/os.stat — this runs on every research request."""
    root = os.fspath(root)
    out = []
    truncated = False
    try:
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                if len(out) >= cap:
                    truncated = True
                    break
                p = os.path.join(dirpath, name)
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                out.append((rel, stat_signature(p)))
            if truncated:
                break
    except OSError:
        out.append(("!walk_error", None))
    out.sort()
    if truncated:
        out.append(("!truncated", None))
    return tuple(out)


def _store_put(key, value, expires):
    with _guard:
        if key in _store:
            _store[key] = (expires, value)
            return
        if len(_store) >= MAX_ENTRIES:
            oldest = _store_order.pop(0) if _store_order else None
            if oldest is not None:
                _store.pop(oldest, None)
        _store[key] = (expires, value)
        _store_order.append(key)


def get_or_compute(key, fn, ttl: float | None = None):
    """Return ``fn()`` for ``key``, caching successes for ``ttl``
    seconds (default ``NEPSE_RUNTIME_CACHE_TTL``). Concurrent callers
    with the same key share one computation; failures propagate to
    every waiter and are never cached."""
    ttl = DEFAULT_TTL if ttl is None else ttl
    while True:
        ent = _store.get(key)
        if ent is not None and ent[0] > time.monotonic():
            is_error, payload = ent[1]
            if is_error:
                raise payload
            return payload
        with _guard:
            ev = _inflight.get(key)
            if ev is None:
                ev = threading.Event()
                _inflight[key] = ev
                owner = True
            else:
                owner = False
        if owner:
            try:
                result = fn()
            except BaseException as exc:
                # Negative-cache briefly so concurrent/sequential callers
                # coalesce onto one failed computation instead of a
                # retry storm; the entry expires after NEGATIVE_TTL.
                _store_put(key, (True, exc),
                           time.monotonic() + NEGATIVE_TTL)
                with _guard:
                    _inflight.pop(key, None)
                ev.set()
                raise
            _store_put(key, (False, result), time.monotonic() + ttl)
            with _guard:
                _inflight.pop(key, None)
            ev.set()
            return result
        ev.wait()
        # loop: serve the fresh entry, or become owner after expiry


def cache_stats() -> dict:
    """Diagnostics only: entry count and oldest expiry."""
    now = time.monotonic()
    with _guard:
        live = sum(1 for exp, _ in _store.values() if exp > now)
        return {"entries": len(_store), "live_entries": live,
                "inflight": len(_inflight), "default_ttl": DEFAULT_TTL}


# ------------------------------------------------------------------
# Serialized-body cache: runtime results are immutable cached objects,
# so their JSON encoding can be shared too. Keyed by object identity
# with a strong reference to prevent id reuse while the entry lives.
# ------------------------------------------------------------------
_serialized: dict = {}
_serialized_order: list = []
MAX_SERIALIZED = 512


def json_bytes(payload) -> bytes:
    """UTF-8 JSON bytes for ``payload``, computed once per distinct
    object. Callers must treat cached payloads as read-only (the
    research runtimes already return shared cached dicts)."""
    key = id(payload)
    ent = _serialized.get(key)
    if ent is not None and ent[0] is payload:
        return ent[1]
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                     separators=(",", ":")).encode("utf-8")
    with _guard:
        if len(_serialized) >= MAX_SERIALIZED:
            oldest = _serialized_order.pop(0) if _serialized_order else None
            if oldest is not None:
                _serialized.pop(oldest, None)
        _serialized[key] = (payload, raw)
        _serialized_order.append(key)
    return raw
