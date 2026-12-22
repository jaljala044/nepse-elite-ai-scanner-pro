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


MAX_TOKEN_LIFETIME = timedelta(hours=24)
CLOCK_SKEW = timedelta(seconds=60)
# Actual repository root (backend/app/research_trust.py -> repo root),
# never the process working directory.
_REPO_ROOT = Path(__file__).resolve().parents[2]


def _default_repo_root() -> Path:
    return _REPO_ROOT


def _parse_dt(value):
    if value is None:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return "INVALID"
    return dt if dt.tzinfo is not None else "INVALID"


def _load_operator_keys(keyring_path: str | None = None,
                        repo_root: str | Path | None = None
                        ) -> tuple[dict, str | None]:
    """Load operator-token keys with metadata. Returns (entries, error).

    entries: {key_id: {"key": bytes, "scopes": list|None,
                       "expires_at": dt|None, "not_before": dt|None,
                       "revoked": bool}}.

    Fail-closed rules (T14):
    - keyring must live OUTSIDE the repository (same confinement as the
      release-gate keyring);
    - duplicate key_ids reject the whole keyring;
    - only entries explicitly marked ``"usage": "operator"`` may mint or
      verify operator tokens — release-signing keys (``usage`` absent or
      ``"release_gate"``) can never grant operator privileges;
    - per-key ``scopes`` restrict the scopes a token may carry.
    """
    path = keyring_path if keyring_path is not None else os.environ.get(
        OPERATOR_KEYRING_ENV)
    root = (Path(repo_root).resolve() if repo_root is not None
            else _default_repo_root())
    if not path:
        return {}, "keyring_not_configured"
    kp = Path(path)
    try:
        kp.resolve().relative_to(root.resolve())
        return {}, "keyring_inside_repository"
    except ValueError:
        pass
    try:
        doc = json.loads(kp.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}, "keyring_unreadable"
    keys = doc.get("keys") if isinstance(doc, dict) else None
    if not isinstance(keys, list):
        return {}, "keyring_malformed"
    entries: dict[str, dict] = {}
    for k in keys:
        if not isinstance(k, dict):
            return {}, "keyring_malformed"
        kid = str(k.get("key_id") or "")
        try:
            key = bytes.fromhex(str(k.get("key_hex")))
        except ValueError:
            continue
        if not kid or len(key) < 16:
            continue
        if kid in entries:
            return {}, "duplicate_key_id"
        if k.get("usage") != "operator":
            continue  # release-signing / unmarked keys: not operator keys
        if k.get("revoked") is True:
            entries[kid] = {"key": key, "revoked": True,
                            "scopes": k.get("scopes"),
                            "expires_at": _parse_dt(k.get("expires_at")),
                            "not_before": _parse_dt(k.get("not_before"))}
            continue
        entries[kid] = {"key": key, "revoked": False,
                        "scopes": (list(k["scopes"])
                                   if isinstance(k.get("scopes"), list)
                                   else None),
                        "expires_at": _parse_dt(k.get("expires_at")),
                        "not_before": _parse_dt(k.get("not_before"))}
    return entries, None


def issue_operator_token(key: bytes, key_id: str, scope,
                         ttl_seconds: int = 3600,
                         now: datetime | None = None) -> str:
    """Mint an operator bearer token. ``scope`` is a string or list of
    scope strings; ``*`` grants all scopes. Lifetime is bounded by
    ``MAX_TOKEN_LIFETIME``. For operator tooling/tests — never call with
    real secrets in committed code."""
    if isinstance(scope, str):
        scopes = [scope]
    else:
        scopes = [str(s) for s in scope]
    if not scopes or any(not s for s in scopes):
        raise ValueError("operator token requires at least one scope")
    ttl = int(ttl_seconds)
    if ttl <= 0 or ttl > MAX_TOKEN_LIFETIME.total_seconds():
        raise ValueError("operator token lifetime out of bounds")
    issued = now or datetime.now(timezone.utc)
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=timezone.utc)
    expires = issued + timedelta(seconds=ttl)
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
    raises; malformed credentials produce reasons, never HTTP 500.
    Enforces: key usage=operator, revocation, key expiry/not-before,
    duplicate key IDs, token iat sanity, bounded lifetime, key-level
    scope ceilings and the required scope.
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
    entries, kerr = _load_operator_keys(keyring_path, repo_root)
    if kerr == "duplicate_key_id":
        out["reasons"].append("keyring_duplicate_key_id")
        return out
    if not entries:
        out["reasons"].append("operator_keyring_unavailable")
        return out
    entry = entries.get(kid)
    if entry is None:
        out["reasons"].append("unknown_signer")
        return out
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if entry.get("revoked"):
        out["reasons"].append("key_revoked")
        return out
    exp_key = entry.get("expires_at")
    if exp_key == "INVALID":
        out["reasons"].append("key_expiry_invalid")
        return out
    if exp_key is not None and exp_key <= ref:
        out["reasons"].append("key_expired")
        return out
    nb = entry.get("not_before")
    if nb == "INVALID":
        out["reasons"].append("key_not_before_invalid")
        return out
    if nb is not None and nb > ref:
        out["reasons"].append("key_not_yet_valid")
        return out
    if (not body or any(c not in
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
            for c in body) or len(sig) != 64
            or any(c not in "0123456789abcdefABCDEF" for c in sig)):
        out["reasons"].append("malformed_token_encoding")
        return out
    try:
        body_bytes = body.encode("ascii")
    except UnicodeEncodeError:
        out["reasons"].append("malformed_token_encoding")
        return out
    expected = hmac.new(entry["key"], body_bytes,
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        out["reasons"].append("invalid_signature")
        return out
    try:
        payload = json.loads(_unb64url(body))
    except (ValueError, UnicodeDecodeError):
        out["reasons"].append("malformed_token_payload")
        return out
    if not isinstance(payload, dict)             or payload.get("kind") != OPERATOR_TOKEN_KIND             or payload.get("key_id") != kid:
        out["reasons"].append("token_payload_mismatch")
        return out
    scopes = payload.get("scopes")
    if (not isinstance(scopes, list) or not scopes
            or any(not isinstance(s, str) or not s for s in scopes)):
        out["reasons"].append("token_scopes_malformed")
        return out
    # token issuance timestamp must exist, be tz-aware and not be in
    # the future beyond clock skew
    iat_dt = _parse_dt(payload.get("iat"))
    if iat_dt in (None, "INVALID"):
        out["reasons"].append("token_iat_invalid")
        return out
    if iat_dt > ref + CLOCK_SKEW:
        out["reasons"].append("token_iat_in_future")
        return out
    exp = payload.get("expires_at")
    exp_dt = _parse_dt(exp)
    if exp_dt in (None, "INVALID"):
        out["reasons"].append("token_expiry_invalid")
        return out
    if exp_dt <= ref:
        out["reasons"].append("token_expired")
        return out
    if exp_dt - iat_dt > MAX_TOKEN_LIFETIME + CLOCK_SKEW:
        out["reasons"].append("token_lifetime_exceeded")
        return out
    # key-level scope ceiling: a key may only mint within its declared
    # scopes ("*" key scope permits any token scope)
    key_scopes = entry.get("scopes")
    if key_scopes is not None:
        allowed = set(key_scopes)
        if (SCOPE_WILDCARD not in allowed
                and (SCOPE_WILDCARD in scopes
                     or any(s not in allowed for s in scopes))):
            out["reasons"].append("scope_exceeds_key")
            return out
    if required_scope is not None and required_scope not in scopes             and SCOPE_WILDCARD not in scopes:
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
    the root, any literal path component is unsafe, any intermediate or
    final path element is a symlink, the target is not a regular file,
    or the manifest fails the optional sha256 pin.
    """
    env = os.environ if env is None else env
    raw_root = str(env.get(BUNDLE_ROOT_ENV) or "").strip()
    if not raw_root:
        return None, "bundle_root_not_configured"
    raw = str(candidate)
    if "\x00" in raw:
        return None, "bundle_path_invalid"
    literal = Path(raw).expanduser()
    if ".." in literal.parts:
        return None, "bundle_path_traversal"
    root = Path(raw_root).expanduser().resolve()
    if not root.is_dir():
        return None, "bundle_root_unavailable"
    try:
        p = literal if literal.is_absolute() else root / literal
        # Validate the literal absolute prefix before dropping it; resolving
        # first could erase a symlink alias into the trusted root.
        if p.is_absolute() and p.parts[:len(root.parts)] != root.parts:
            return None, "bundle_path_escape"
        # reject intermediate symlinks on the literal path first
        cur = root
        rel_parts = p.relative_to(root).parts if not p.is_absolute() \
            else p.parts[len(root.parts):]
        for part in rel_parts[:-1]:
            cur = cur / part
            if cur.is_symlink():
                return None, "symlink_in_bundle_path"
        resolved = p.resolve()
        if not resolved.is_relative_to(root):
            return None, "bundle_path_escape"
        cur = root
        for part in resolved.relative_to(root).parts[:-1]:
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
