"""Runtime generation manifest — atomic activation boundary (T09).

A ``runtime_generation_manifest.v1`` document pins the complete set of
runtime evidence artifacts (security master, quarantine ledger,
corporate actions, provenance sidecars, admission/resolution
manifests) by environment variable name and SHA-256. When
``NEPSE_RUNTIME_GENERATION_JSON`` + ``NEPSE_RUNTIME_GENERATION_SHA256``
are configured, every pinned runtime artifact must match its manifest
digest — a mixed generation (e.g. a new security master paired with a
stale quarantine ledger or revoked approval sidecar) fails closed.

Revocation, supersession and expiry are honored: a manifest declaring
``revoked_at``/``superseded_by``/``status`` REVOKED/SUPERSEDED or an
elapsed ``valid_until`` authorizes nothing. Enforcement is opt-in via
environment; when unset, per-artifact pins apply exactly as before.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

GENERATION_SCHEMA = "runtime_generation_manifest.v1"
_MANIFEST_ENV = "NEPSE_RUNTIME_GENERATION_JSON"
_MANIFEST_SHA_ENV = "NEPSE_RUNTIME_GENERATION_SHA256"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
# Env vars whose artifacts participate in generation consistency.
TRACKED_ENVS = frozenset({
    "NEPSE_SECURITY_MASTER_JSON",
    "NEPSE_SECURITY_MASTER_PROVENANCE_JSON",
    "NEPSE_CORPORATE_ACTIONS_JSON",
    "NEPSE_QUARANTINE_LEDGER",
})


def enforcement_enabled(environ=None) -> bool:
    env = os.environ if environ is None else environ
    return bool(env.get(_MANIFEST_ENV, "").strip()
                and env.get(_MANIFEST_SHA_ENV, "").strip())


def _parse_dt(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt


def load_generation(path, expected_sha256):
    """Load and validate a generation manifest.

    Returns ``(manifest_or_None, errors)``. The manifest bytes must
    match ``expected_sha256``; schema, artifact entries, revocation and
    expiry are all validated — a correct digest alone never authorizes
    a generation.
    """
    errors: list[str] = []
    try:
        raw = Path(path).expanduser().read_bytes()
    except Exception as exc:
        return None, [f"generation manifest unreadable: "
                      f"{type(exc).__name__}"]
    if hashlib.sha256(raw).hexdigest() != str(expected_sha256).lower():
        return None, ["generation manifest sha256 mismatch"]
    try:
        doc = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return None, [f"generation manifest not JSON: {exc}"]
    if not isinstance(doc, dict):
        return None, ["generation manifest must be a JSON object"]
    if doc.get("schema_version") != GENERATION_SCHEMA:
        errors.append(f"schema_version must be {GENERATION_SCHEMA!r}")
    artifacts = doc.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        errors.append("artifacts must be a non-empty object")
        artifacts = {}
    for name, entry in artifacts.items():
        tag = f"artifacts[{name!r}]"
        if name not in TRACKED_ENVS:
            errors.append(f"{tag}: untracked environment variable")
        if not isinstance(entry, dict):
            errors.append(f"{tag}: not an object")
            continue
        sha = entry.get("sha256")
        fpath = entry.get("path")
        if not (isinstance(sha, str) and _HEX64.match(sha.lower())):
            errors.append(f"{tag}: invalid sha256")
        if not (isinstance(fpath, str) and fpath.strip()):
            errors.append(f"{tag}: missing path")
    if doc.get("revoked_at") or doc.get("superseded_by") or \
            doc.get("status") in ("REVOKED", "SUPERSEDED"):
        errors.append("generation revoked or superseded")
    valid_until = doc.get("valid_until")
    if valid_until is not None:
        until = _parse_dt(valid_until)
        if until is None:
            errors.append("invalid valid_until")
        elif until <= datetime.now(timezone.utc):
            errors.append("generation authorization expired")
    if errors:
        return None, errors
    return doc, []


def _configured_generation(environ=None):
    """Return (manifest, error_reason). error_reason is None on success,
    'unconfigured' when enforcement is off, else a rejection token."""
    env = os.environ if environ is None else environ
    mpath = env.get(_MANIFEST_ENV, "").strip()
    msha = env.get(_MANIFEST_SHA_ENV, "").strip()
    if not mpath and not msha:
        return None, "unconfigured"
    if not mpath or not msha or not _HEX64.match(msha.lower()):
        return None, "generation_manifest_invalid_pin"
    manifest, errors = load_generation(mpath, msha)
    if manifest is None:
        return None, "generation_manifest_rejected:" + \
            (errors[0] if errors else "unknown")
    return manifest, None


def artifact_authorized(env_name: str, path, environ=None) -> bool:
    """True when generation enforcement is off, or the artifact at
    ``path`` matches the manifest digest pinned for ``env_name``.

    Fails closed: a tracked env var missing from the manifest, a digest
    mismatch, or an invalid/revoked manifest all return False for
    tracked artifacts. Untracked env vars are unaffected.
    """
    if env_name not in TRACKED_ENVS:
        return True
    manifest, reason = _configured_generation(environ)
    if reason == "unconfigured":
        return True
    if manifest is None:
        return False
    entry = (manifest.get("artifacts") or {}).get(env_name)
    if not isinstance(entry, dict):
        return False
    try:
        raw = Path(path).expanduser().read_bytes()
    except Exception:
        return False
    return hashlib.sha256(raw).hexdigest() == \
        str(entry.get("sha256", "")).lower()


def generation_status(environ=None) -> dict:
    """Diagnostic snapshot for ops endpoints (AC-03 style reasons)."""
    env = os.environ if environ is None else environ
    mpath = env.get(_MANIFEST_ENV, "").strip()
    if not mpath and not env.get(_MANIFEST_SHA_ENV, "").strip():
        return {"status": "unconfigured",
                "detail": "generation manifest pin not set; "
                          "per-artifact pins apply"}
    manifest, reason = _configured_generation(environ)
    if manifest is None:
        tier = (reason or "").split(":", 1)[0]
        return {"status": "invalid",
                "detail": reason or "generation manifest rejected",
                "authorization": tier}
    tracked = sorted(set(TRACKED_ENVS) &
                     set(manifest.get("artifacts") or {}))
    return {"status": "configured",
            "detail": f"generation {manifest.get('generation_id', '?')} "
                      f"pins {len(tracked)} tracked artifacts",
            "authorization": "independently_authorized",
            "generation_id": manifest.get("generation_id"),
            "tracked_artifacts": tracked}
