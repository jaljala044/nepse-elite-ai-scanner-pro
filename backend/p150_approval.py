"""Consumer-side verification of p150.approval.v1 HMAC attestations.

Mirrors the producer contract
(``docs/P150_SCANNER_REFERENCE_PRODUCER_CONSUMER_CONTRACT_2026-12-01.md``
in Nepse-master-data): every accepted admission/resolution decision in
an ``authenticated_admission_manifest.v1`` /
``quarantine_resolution_manifest.v1`` document must carry an
``approval`` object ``{authority_id, key_id, signature}`` where the
signature is ``hmac-sha256:<hex>`` over the canonical JSON of::

    {"approval_schema": "p150.approval.v1",
     "decision_kind": "authenticated_admission_decision |
                       quarantine_resolution_decision",
     "authority_id": ..., "key_id": ...,
     "decision": <normalized decision fields excluding approval>}

The consumer never trusts asserted approval fields: the authority must
exist in a digest-pinned ``p150.approval_authorities.v1`` registry
(``active``, policy/use scoped, within validity window, unrevoked) and
the HMAC must verify under the externally supplied approval key
(``--approval-key-file`` or ``NEPSE_APPROVAL_KEY``; 64-hex decodes to
bytes, otherwise >=16 raw bytes). An empty registry or missing key
authorizes nothing — production stays fail-closed.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path

POLICY_VERSION = "p150.authorization.v1"
APPROVAL_SCHEMA = "p150.approval.v1"
ADMISSION_KIND = "authenticated_admission_decision"
QUARANTINE_KIND = "quarantine_resolution_decision"
REGISTRY_SCHEMA_MARKER = "p150.approval_authorities.v1"
APPROVAL_PREFIX = "hmac-sha256:"
APPROVAL_ENV_KEY = "NEPSE_APPROVAL_KEY"
REPO_ROOT = Path(__file__).resolve().parent.parent
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _nonempty(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _parse_aware(value):
    if not _nonempty(value):
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt


def _iso_day(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value else None


def canonical_security_id(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 1 <= value <= 9999999999 else None
    if isinstance(value, str) and value.isdigit() and len(value) <= 10:
        n = int(value)
        if str(n) != value or n < 1:
            return None
        return value
    return None


def load_authority_registry(path, expected_sha256) -> tuple[dict | None, list[str]]:
    """Load a digest-pinned ``p150.approval_authorities.v1`` registry.

    Returns ({(authority_id, key_id): entry}, errors). The registry
    file bytes must match ``expected_sha256``; an empty or absent
    registry yields an empty mapping — which authorizes nothing.
    """
    errors: list[str] = []
    try:
        raw = Path(path).expanduser().read_bytes()
    except Exception as exc:
        return None, [f"authority registry unreadable: "
                      f"{type(exc).__name__}"]
    if hashlib.sha256(raw).hexdigest() != str(expected_sha256).lower():
        return None, ["authority registry sha256 does not match pin"]
    try:
        doc = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return None, [f"authority registry not JSON: {exc}"]
    if not isinstance(doc, dict):
        return None, ["authority registry must be a JSON object"]
    if doc.get("approval_authority_registry") != REGISTRY_SCHEMA_MARKER:
        errors.append("authority registry schema marker mismatch")
    entries = doc.get("authorities")
    if not isinstance(entries, list):
        errors.append("authorities must be a list")
        entries = []
    registry: dict[tuple[str, str], dict] = {}
    for index, entry in enumerate(entries):
        tag = f"authorities[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{tag}: not an object")
            continue
        aid = entry.get("authority_id")
        kid = entry.get("key_id")
        if not _nonempty(aid) or not _nonempty(kid):
            errors.append(f"{tag}: missing authority_id/key_id")
            continue
        key = (aid.strip(), kid.strip())
        if key in registry:
            errors.append(f"{tag}: duplicate authority_id/key_id")
            continue
        registry[key] = entry
    if errors:
        return None, errors
    return registry, []


def load_approval_key(key_file=None, environ=None) -> bytes | None:
    """Load the approval HMAC key from a file outside the repository or
    ``NEPSE_APPROVAL_KEY``. 64-hex values decode to bytes; anything else
    must be at least 16 bytes. Returns None when unavailable."""
    env = os.environ if environ is None else environ
    material = b""
    if key_file:
        kf = Path(key_file).expanduser().resolve()
        try:
            kf.relative_to(REPO_ROOT)
            return None  # key material must never live in the repo
        except ValueError:
            pass
        try:
            if not kf.is_file():
                return None
            material = kf.read_bytes().strip()
        except OSError:
            return None
    else:
        material = env.get(APPROVAL_ENV_KEY, "").strip().encode()
    if not material:
        return None
    try:
        text = material.decode("ascii")
    except UnicodeDecodeError:
        text = ""
    if len(text) == 64 and _HEX64.match(text):
        return bytes.fromhex(text)
    return material if len(material) >= 16 else None


def authority_errors(entry: dict, permitted_use, now=None) -> list[str]:
    """Mirror of the producer's authority-entry checks: active status,
    policy/use scope, validity window, revocation."""
    errors: list[str] = []
    now = now or datetime.now(timezone.utc)
    if entry.get("status") != "active":
        errors.append("approval_authority_not_active")
    pvs = entry.get("policy_versions") or []
    pus = entry.get("permitted_uses") or []
    if POLICY_VERSION not in pvs and "*" not in pvs:
        errors.append("approval_authority_policy_mismatch")
    if permitted_use not in pus and "*" not in pus:
        errors.append("approval_authority_use_mismatch")
    nb = _parse_aware(entry.get("not_before")) \
        if entry.get("not_before") not in (None, "") else None
    ex = _parse_aware(entry.get("expires_at")) \
        if entry.get("expires_at") not in (None, "") else None
    if entry.get("not_before") not in (None, "") and nb is None:
        errors.append("approval_authority_not_before_invalid")
    elif nb and nb > now:
        errors.append("approval_authority_not_yet_valid")
    if entry.get("expires_at") not in (None, "") and ex is None:
        errors.append("approval_authority_expires_at_invalid")
    elif ex and ex <= now:
        errors.append("approval_authority_expired")
    if entry.get("revoked_at") not in (None, ""):
        errors.append("approval_authority_revoked")
    return errors


def compute_signature(kind: str, bound: dict, key: bytes,
                      authority_id: str, key_id: str) -> str:
    """Public signer for synthetic test fixtures and provisioning
    tooling — never used to fabricate production approvals."""
    return _sign(kind, bound, key, authority_id, key_id)


def _sign(kind, bound, key, authority_id, key_id) -> str:
    payload = {"approval_schema": APPROVAL_SCHEMA,
               "decision_kind": kind,
               "authority_id": authority_id,
               "key_id": key_id,
               "decision": bound}
    return APPROVAL_PREFIX + hmac.new(
        key, _canonical(payload), hashlib.sha256).hexdigest()


def verify_approval(kind: str, bound: dict, approval,
                    registry: dict | None, key: bytes | None) -> list[str]:
    """Verify one decision's approval attestation. Any missing piece —
    approval object, trusted authority, active unexpired entry, key,
    well-formed signature, HMAC match — is a rejection."""
    errors: list[str] = []
    if not isinstance(approval, dict):
        return ["missing_approval_attestation"]
    aid = approval.get("authority_id")
    kid = approval.get("key_id")
    sig = approval.get("signature")
    if not _nonempty(aid) or not _nonempty(kid):
        errors.append("missing_approval_authority")
    entry = (registry or {}).get(
        (str(aid or "").strip(), str(kid or "").strip()))
    if entry is None:
        errors.append("untrusted_approval_authority")
    else:
        errors.extend(authority_errors(entry, bound.get("permitted_use")))
    if key is None:
        errors.append("missing_trusted_approval_key")
    if not _nonempty(sig) or not str(sig).startswith(APPROVAL_PREFIX):
        errors.append("invalid_approval_signature_format")
    elif key is not None and entry is not None and not errors:
        expected = _sign(kind, bound, key, str(aid).strip(),
                         str(kid).strip())
        if not hmac.compare_digest(str(sig), expected):
            errors.append("approval_signature_mismatch")
    return errors


def decision_lifecycle_errors(decision: dict) -> list[str]:
    """Mirror of producer ``_lifecycle_errors``: not_before/expires_at
    consistency and expiry against now."""
    errors: list[str] = []
    now = datetime.now(timezone.utc)
    decided = _parse_aware(decision.get("decided_at"))
    nb = _parse_aware(decision.get("not_before")) \
        if decision.get("not_before") not in (None, "") else None
    ex = _parse_aware(decision.get("expires_at")) \
        if decision.get("expires_at") not in (None, "") else None
    if decision.get("not_before") not in (None, "") and nb is None:
        errors.append("invalid_not_before")
    if decision.get("expires_at") not in (None, "") and ex is None:
        errors.append("invalid_expires_at")
    if nb and decided and nb > decided:
        errors.append("not_before_after_decided_at")
    if ex and decided and ex <= decided:
        errors.append("expires_at_not_after_decided_at")
    if ex and ex <= now:
        errors.append("approval_expired")
    sup = decision.get("supersedes")
    if sup is not None and (not isinstance(sup, list)
                            or any(not _nonempty(x) for x in sup)):
        errors.append("invalid_supersedes")
    return errors


def _optional_fields(entry: dict, bound: dict) -> None:
    for opt in ("not_before", "expires_at"):
        if entry.get(opt) not in (None, ""):
            bound[opt] = entry[opt]
    if entry.get("supersedes"):
        bound["supersedes"] = sorted(set(entry["supersedes"]))


def normalize_admission_bound(entry: dict) -> tuple[dict | None, list[str]]:
    """Reconstruct the producer's normalized admission decision from a
    manifest entry (everything except ``approval``)."""
    errors: list[str] = []
    sid = canonical_security_id(entry.get("security_id"))
    if sid is None:
        errors.append("invalid_security_id")
    symbol = entry.get("symbol")
    if not _nonempty(symbol):
        errors.append("missing_symbol")
        symbol = ""
    else:
        symbol = symbol.strip().upper()
    interval = entry.get("approved_lifecycle_interval")
    if not isinstance(interval, dict):
        errors.append("missing_approved_lifecycle_interval")
        interval = {}
    vf = _iso_day(interval.get("valid_from"))
    vt_raw = interval.get("valid_to")
    vt = None if vt_raw in (None, "") else _iso_day(vt_raw)
    if vf is None:
        errors.append("invalid_lifecycle_valid_from")
    if vt_raw not in (None, "") and vt is None:
        errors.append("invalid_lifecycle_valid_to")
    if vf and vt and vt < vf:
        errors.append("lifecycle_interval_inverted")
    evidence_ids = entry.get("evidence_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids \
            or any(not _nonempty(x) for x in evidence_ids):
        errors.append("missing_evidence_ids")
        evidence_ids = []
    artifact = entry.get("source_artifact")
    if not isinstance(artifact, dict):
        errors.append("missing_source_artifact")
        artifact = {}
    if not _nonempty(artifact.get("path")) \
            or not _HEX64.match(str(artifact.get("sha256", "")).lower()):
        errors.append("invalid_source_artifact_binding")
    errors.extend(decision_lifecycle_errors(entry))
    if errors:
        return None, errors
    bound = {
        "decision_id": entry["decision_id"].strip(),
        "security_id": sid,
        "symbol": symbol,
        "approved_lifecycle_interval": {"valid_from": vf,
                                        "valid_to": vt},
        "evidence_ids": sorted(set(evidence_ids)),
        "source_artifact": {
            "path": artifact["path"],
            "sha256": artifact["sha256"]},
        "reviewer": entry["reviewer"].strip(),
        "decided_at": entry["decided_at"],
        "policy_version": POLICY_VERSION,
        "permitted_use": entry["permitted_use"],
        "authorization": "APPROVED",
        "independent_review": True,
    }
    _optional_fields(entry, bound)
    return bound, []


def normalize_quarantine_bound(entry: dict) -> tuple[dict | None, list[str]]:
    """Reconstruct the producer's normalized quarantine-resolution
    decision from a manifest entry (everything except ``approval``)."""
    errors: list[str] = []
    if not _nonempty(entry.get("decision_id")) \
            or not _nonempty(entry.get("independent_decision_id")):
        errors.append("missing_decision_id")
    key = entry.get("quarantine_key")
    if not isinstance(key, dict):
        errors.append("missing_quarantine_key")
        key = {}
    sid = canonical_security_id(key.get("security_id"))
    if sid is None:
        errors.append("invalid_quarantine_security_id")
    if not _nonempty(key.get("symbol")) \
            or _iso_day(key.get("trade_date")) is None \
            or not _nonempty(key.get("price_basis")):
        errors.append("invalid_quarantine_key")
    original = entry.get("original_exception")
    if not isinstance(original, dict) or not (
            _nonempty(original.get("exception_id"))
            or _nonempty(original.get("evidence_ref"))):
        errors.append("missing_original_exception")
    evidence_ids = entry.get("supporting_evidence_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids \
            or any(not _nonempty(x) for x in evidence_ids):
        errors.append("missing_supporting_evidence_ids")
        evidence_ids = []
    artifact = entry.get("source_artifact")
    if not isinstance(artifact, dict):
        errors.append("missing_source_artifact")
        artifact = {}
    if not _nonempty(artifact.get("path")) \
            or not _HEX64.match(str(artifact.get("sha256", "")).lower()):
        errors.append("invalid_source_artifact_binding")
    errors.extend(decision_lifecycle_errors(entry))
    if errors:
        return None, errors
    bound = {
        "decision_id": entry["decision_id"].strip(),
        "independent_decision_id": entry["independent_decision_id"].strip(),
        "quarantine_key": {
            "security_id": sid,
            "symbol": key["symbol"].strip().upper(),
            "trade_date": key["trade_date"],
            "price_basis": key["price_basis"].strip()},
        "original_exception": original,
        "supporting_evidence_ids": sorted(set(evidence_ids)),
        "source_artifact": {
            "path": artifact["path"],
            "sha256": artifact["sha256"]},
        "reviewer": entry["reviewer"].strip(),
        "decided_at": entry["decided_at"],
        "policy_version": POLICY_VERSION,
        "permitted_use": entry["permitted_use"],
        "resolution": "RELEASE_FROM_QUARANTINE",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    _optional_fields(entry, bound)
    return bound, []


def superseded_ids(doc: dict) -> set[str]:
    """decision_ids the manifest itself marks as superseded — they must
    never authorize even if present in the entries list."""
    raw = doc.get("superseded_decision_ids")
    if not isinstance(raw, list):
        return set()
    return {x.strip() for x in raw
            if isinstance(x, str) and x.strip()}


def approval_context(path, sha256, key_file=None, environ=None):
    """Convenience: load (registry, key, errors) for CLI wiring.
    Returns (registry_or_None, key_or_None, errors)."""
    errors: list[str] = []
    registry = None
    key = load_approval_key(key_file, environ=environ)
    if path is None:
        registry = {}
        if key is None:
            errors.append("no approval authority registry or key "
                          "configured; signed decisions cannot verify")
        return registry, key, errors
    if not sha256:
        errors.append("--approval-authorities-sha256 required with "
                      "--approval-authorities")
        return None, key, errors
    registry, reg_errors = load_authority_registry(path, sha256)
    errors.extend(reg_errors)
    return registry, key, errors
