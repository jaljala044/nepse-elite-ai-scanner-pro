"""Trust-tier separation for research evidence inputs (T01).

Caller-supplied dicts are always ``caller_attested`` — their internal
``status``/``verified`` labels are claims, not proof. Only records loaded
from the append-only evidence store (payload-hash verified) or explicitly
marked producer manifests may carry a stronger trust tier. Outputs must
never let caller-attested labels establish trusted eligibility.
"""
from __future__ import annotations

from typing import Any

TRUST_CALLER_ATTESTED = "caller_attested"
TRUST_AUTHENTICATED_STORE = "authenticated_store"
TRUST_PRODUCER_MANIFEST = "producer_manifest"
TRUSTED_TIERS = {TRUST_AUTHENTICATED_STORE, TRUST_PRODUCER_MANIFEST}


def stamp_trust(item: Any, tier: str = TRUST_CALLER_ATTESTED) -> Any:
    """Return a copy of an evidence item labelled with its trust tier.

    The trust tier is server-controlled: any caller-supplied
    ``trust_tier`` claim is overwritten. ``producer_manifest`` is reserved
    for verified producer-manifest consumers and is never assigned to
    inline caller input.
    """
    if not isinstance(item, dict):
        return item
    stamped = dict(item)
    stamped["trust_tier"] = tier
    return stamped


def stamp_mapping(evidence: dict | None) -> dict:
    """Stamp every top-level evidence item in a gate-evidence mapping."""
    if not isinstance(evidence, dict):
        return {}
    return {key: stamp_trust(value) for key, value in evidence.items()}


def resolve_record_ids(record_ids: list[str] | None,
                       database_path: str | None = None) -> tuple[dict, list[str]]:
    """Load evidence-store records by ID as authenticated inputs.

    Returns ({record_id: stamped_item}, errors). Records that cannot be
    loaded or whose stored payload fails integrity checks are omitted and
    reported — never silently trusted.
    """
    from . import evidence_store

    items: dict[str, Any] = {}
    errors: list[str] = []
    if not record_ids:
        return items, errors
    if not isinstance(record_ids, list) or any(
            not isinstance(rid, str) or not rid.strip() for rid in record_ids):
        return {}, ["evidence_record_ids_must_be_nonblank_strings"]
    for record_id in record_ids:
        try:
            record = evidence_store.load_evidence_record(
                record_id=record_id, database_path=database_path)
        except Exception as exc:  # store unavailable or corrupt
            errors.append(f"{record_id}: load_failed:{type(exc).__name__}")
            continue
        if record is None:
            errors.append(f"{record_id}: not_found")
            continue
        payload = record.get("payload") if isinstance(record, dict) else None
        if not isinstance(payload, dict):
            errors.append(f"{record_id}: payload_missing")
            continue
        stamped = stamp_trust(payload, TRUST_AUTHENTICATED_STORE)
        stamped["_record_id"] = record_id
        items[record_id] = stamped
    return items, errors


def merge_evidence(inline: dict | None,
                   record_ids: list[str] | None = None,
                   database_path: str | None = None,
                   record_key_prefix: str = "store:") -> tuple[dict, dict]:
    """Merge caller-attested inline evidence with store-authenticated items.

    Store records are keyed ``store:<record_id>`` so callers cannot collide
    with inline gate names. Returns (merged_evidence, resolution_report).
    """
    merged = stamp_mapping(inline)
    report = {"caller_attested_keys": sorted(merged),
              "authenticated_records": [], "errors": []}
    if record_ids:
        store_items, errors = resolve_record_ids(record_ids, database_path)
        report["errors"] = errors
        for record_id, item in store_items.items():
            key = f"{record_key_prefix}{record_id}"
            merged[key] = item
            report["authenticated_records"].append(record_id)
    return merged, report


# ---------------------------------------------------------------------------
# Operator authentication (P0 remediation D2/D3)
#
# Reuses the release-gate keyring architecture: an operator keyring JSON
# ({"keys": [{"key_id", "key_hex"}]}) referenced by NEPSE_OPERATOR_KEYRING and
# refused inside the repository by canonical_history_consumer._load_keyring.
# Bearer tokens are ``<key_id>.<payload_b64url>.<sig>`` where payload is the
# canonical JSON {"kind", "key_id", "scope", "expires_at"} and sig is
# "hmac-sha256:" + HMAC-SHA256(key, payload_bytes). Verification fails closed:
# missing/malformed credentials, unknown key ids, bad signatures, expired
# tokens, missing scopes and an unconfigured or in-repo keyring all reject.
# ---------------------------------------------------------------------------

import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

OPERATOR_TOKEN_KIND = "nepse_operator_token"
OPERATOR_KEYRING_ENV = "NEPSE_OPERATOR_KEYRING"

SCOPE_CONSUMER_IMPORT = "consumer:import"
SCOPE_CONSUMER_STATUS = "consumer:status"
SCOPE_CONSUMER_ACTIVATE = "consumer:activate"
SCOPE_CONSUMER_ROLLBACK = "consumer:rollback"
SCOPE_WILDCARD = "*"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64url(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _operator_keyring(keyring_path: str | None = None,
                      repo_root: str | Path | None = None) -> dict[str, bytes]:
    """Load the operator keyring. Fail closed (empty dict) when unset,
    unreadable, malformed, or located inside the repository."""
    from . import canonical_history_consumer as chc

    path = keyring_path if keyring_path is not None else os.environ.get(
        OPERATOR_KEYRING_ENV)
    root = Path(repo_root).resolve() if repo_root else Path.cwd().resolve()
    return chc._load_keyring(path, root)


def issue_operator_token(key: bytes, key_id: str, scope,
                         ttl_seconds: int = 3600,
                         now: datetime | None = None) -> str:
    """Mint an operator bearer token. ``scope`` is a string or list of
    scope strings; ``*`` grants all scopes. For operator tooling/tests —
    never call with real secrets in committed code."""
    if isinstance(scope, str):
        scopes = [scope]
    else:
        scopes = [str(s) for s in scope]
    if not scopes or any(not s for s in scopes):
        raise ValueError("operator token requires at least one scope")
    issued = now or datetime.now(timezone.utc)
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=timezone.utc)
    expires = issued + timedelta(seconds=int(ttl_seconds))
    payload = {
        "kind": OPERATOR_TOKEN_KIND,
        "key_id": str(key_id),
        "scopes": sorted(set(scopes)),
        "iat": issued.isoformat(),
        "expires_at": expires.isoformat(),
    }
    body = _b64url(json.dumps(payload, sort_keys=True,
                              separators=(",", ":")).encode())
    sig = hmac.new(key, body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{key_id}.{body}.{sig}"


def verify_operator_token(authorization: str | None, *,
                          required_scope: str | None = None,
                          keyring_path: str | None = None,
                          repo_root: str | Path | None = None,
                          now: datetime | None = None
                          ) -> dict[str, Any]:
    """Authenticate an ``Authorization: Bearer <token>`` header value.

    Returns {"ok", "reasons", "key_id", "scopes", "expires_at"}. Never
    raises; every failure mode appends a machine-readable reason and
    ok=False. When ``required_scope`` is given the token must carry that
    scope or ``*``.
    """
    out = {"ok": False, "reasons": [], "key_id": None, "scopes": [],
           "expires_at": None}
    if not isinstance(authorization, str) or not authorization.strip():
        out["reasons"].append("missing_credentials")
        return out
    token = authorization.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    parts = token.split(".")
    if len(parts) != 3 or not all(parts):
        out["reasons"].append("malformed_token")
        return out
    kid, body, sig = parts
    keyring = _operator_keyring(keyring_path, repo_root)
    if not keyring:
        out["reasons"].append("operator_keyring_unavailable")
        return out
    key = keyring.get(kid)
    if key is None:
        out["reasons"].append("unknown_signer")
        return out
    expected = hmac.new(key, body.encode("ascii"),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        out["reasons"].append("invalid_signature")
        return out
    try:
        payload = json.loads(_unb64url(body))
    except (ValueError, UnicodeDecodeError):
        out["reasons"].append("malformed_token_payload")
        return out
    if not isinstance(payload, dict) \
            or payload.get("kind") != OPERATOR_TOKEN_KIND \
            or payload.get("key_id") != kid:
        out["reasons"].append("token_payload_mismatch")
        return out
    scopes = payload.get("scopes")
    if (not isinstance(scopes, list) or not scopes
            or any(not isinstance(s, str) or not s for s in scopes)):
        out["reasons"].append("token_scopes_malformed")
        return out
    exp = payload.get("expires_at")
    try:
        exp_dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        if exp_dt.tzinfo is None:
            raise ValueError
    except (TypeError, ValueError):
        out["reasons"].append("token_expiry_invalid")
        return out
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if exp_dt <= ref:
        out["reasons"].append("token_expired")
        return out
    if required_scope is not None and required_scope not in scopes \
            and SCOPE_WILDCARD not in scopes:
        out["reasons"].append("insufficient_scope")
        return out
    out.update({"ok": True, "key_id": kid, "scopes": list(scopes),
                "expires_at": exp_dt.isoformat()})
    return out


# ---------------------------------------------------------------------------
# Bundle path confinement (P0 remediation D4)
#
# Callers may select a bundle only beneath the operator-configured trusted
# root (NEPSE_BUNDLE_ROOT). Optional byte pin NEPSE_BUNDLE_SHA256 rejects
# substituted manifests. Symlinks, traversal and escapes fail closed.
# ---------------------------------------------------------------------------

BUNDLE_ROOT_ENV = "NEPSE_BUNDLE_ROOT"
BUNDLE_SHA256_ENV = "NEPSE_BUNDLE_SHA256"


def resolve_confined_bundle_path(candidate: str | Path,
                                 *, env: dict | None = None
                                 ) -> tuple[Path | None, str | None]:
    """Resolve ``candidate`` inside the configured bundle root.

    Returns (path, None) on success or (None, reason) on rejection.
    Fails closed when NEPSE_BUNDLE_ROOT is unset, the candidate escapes
    the root (including via symlink), is not a regular file, or fails
    the optional sha256 pin.
    """
    env = os.environ if env is None else env
    raw_root = str(env.get(BUNDLE_ROOT_ENV) or "").strip()
    if not raw_root:
        return None, "bundle_root_not_configured"
    root = Path(raw_root).expanduser().resolve()
    if not root.is_dir():
        return None, "bundle_root_unavailable"
    try:
        p = Path(candidate).expanduser()
        if not p.is_absolute():
            p = root / p
        resolved = p.resolve()
        if not resolved.is_relative_to(root):
            return None, "bundle_path_escape"
        rel = resolved.relative_to(root)
        # every component under root must not be a symlink
        cur = root
        for part in rel.parts[:-1]:
            cur = cur / part
            if cur.is_symlink():
                return None, "symlink_in_bundle_path"
        if resolved.is_symlink() or (p.exists() and p.is_symlink()):
            return None, "symlink_in_bundle_path"
        if not resolved.is_file():
            return None, "bundle_not_regular_file"
    except (OSError, ValueError):
        return None, "bundle_path_invalid"
    pin = str(env.get(BUNDLE_SHA256_ENV) or "").strip()
    if pin:
        if len(pin) != 64 or any(c not in "0123456789abcdefABCDEF"
                                 for c in pin):
            return None, "bundle_pin_invalid"
        digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
        if digest != pin.lower():
            return None, "bundle_sha256_mismatch"
    return resolved, None
