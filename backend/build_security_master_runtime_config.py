"""Provisioning adapter: master-data security-master CSV -> runtime JSON.

Converts the approved master-data ``security_master.csv`` artifact into the
``NEPSE_SECURITY_MASTER_JSON`` record list consumed by the portfolio
evidence boundary. The mapping is deliberately fail-closed:

- ``--expected-sha256`` must match the input artifact's SHA-256; the
  export refuses unverified input bytes.
- ``--admission`` must point at the independent admission manifest
  (``{"admitted_security_ids": [...]}``) produced by the release-gated
  pipeline. Verification flags are set only for admitted identities —
  CSV lifecycle assertions alone can never verify an identity.
- ``stable_id_verified`` additionally requires primary lifecycle
  evidence; ``effective_date_verified`` additionally requires a valid
  populated ``lifecycle_valid_from``.
- ``valid_from`` falls back to ``classification_trading_start_date`` only
  as the record's coverage boundary; it never upgrades verification.
- Malformed lifecycle dates, duplicate or conflicting identities and
  overlapping lifecycle intervals abort the export.
- Empty exports are rejected; output is published atomically so a failed
  run never disturbs a previously valid artifact.

Usage (from ``backend/``)::

    python build_security_master_runtime_config.py \
        --input ../Nepse-master-data/security_master/security_master.csv \
        --expected-sha256 <64-hex> \
        --admission ../Nepse-master-data/evidence/release_gate_approval.json \
        --output /etc/nepse/security_master.json \
        --report /var/log/security_master_runtime_report.json

The emitted JSON is configuration input, not an admission decision:
``admitted_records`` semantics are unchanged and review-only until the
release gate approves.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from app import temporal_registry

import p150_approval

_STATUS_MAP = {"A": "active", "S": "suspended", "D": "delisted",
               "I": "inactive", "P": "pending"}
_INSTRUMENT_MAP = {"equity": "equity", "mutual_fund": "mutual_fund",
                   "mutual fund": "mutual_fund",
                   "non_convertible_debenture": "non_convertible_debenture",
                   "debenture": "non_convertible_debenture",
                   "convertible_debenture": "convertible_debenture",
                   "preference_share": "preference_share",
                   "other": "other"}
_TIER_MAP = {
    "verified_primary_notice": "primary_nepse_notice",
    "verified_secondary_notice": "secondary_notice",
    "verified_secondary_first_trade_archive_match":
        "secondary_first_trade_archive_match",
    "unverified": "current_snapshot_only",
}
_REQUIRED_COLUMNS = {
    "security_id", "symbol", "instrument_type", "active_status",
    "classification_trading_start_date", "lifecycle_valid_from",
    "lifecycle_valid_to", "lifecycle_evidence_status",
    "lifecycle_evidence_uri",
}
_HEX64 = frozenset("0123456789abcdef")


def _canonical_sid(value) -> str | None:
    """Canonical positive integer security id: no signs, zeros or padding."""
    sid = str(value or "").strip()
    if not sid.isdigit() or len(sid) > 10:
        return None
    parsed = int(sid)
    if parsed < 1 or str(parsed) != sid:
        return None
    return sid


def _parse_day(value: str, field: str, errors: list[str], tag: str):
    """Strict date parse: empty -> None; malformed -> recorded error."""
    text = (value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        errors.append(f"{tag}: malformed {field} {text!r}")
        return None


ADMISSION_MANIFEST_SCHEMA = "authenticated_admission_manifest.v1"
POLICY_VERSION = "p150.authorization.v1"
# permitted_use values that may authorize security-master identity/date
# verification. Research scopes and unrelated uses never qualify.
IDENTITY_AUTHORIZING_USES = frozenset({
    "security_master_identity", "security_master_valuation", "valuation"})


def _iso_day(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value.strip() else None


def _aware_not_future(value) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    return dt.tzinfo is not None and dt.utcoffset() is not None \
        and dt <= datetime.now(timezone.utc)


def load_admission_manifest(
        path: Path, expected_sha256: str, *,
        approval_registry: dict | None = None,
        approval_key: bytes | None = None
        ) -> tuple[dict[str, list[dict]] | None, dict, list[str]]:
    """Load an ``authenticated_admission_manifest.v1`` document.

    Returns (grants, report, errors) where grants maps canonical
    security_id -> list of authorization grants
    ``{"valid_from": date, "valid_to": date|None, "permitted_use": str,
    "decision_id": str, "symbol": str}``. Every accepted admission must
    bind security identity, symbol, approved lifecycle interval,
    evidence ids, source artifact digest, independent decision id,
    authorized reviewer, approval timestamp, policy version, permitted
    use, carry no revocation or supersession — and, when entries are
    present, verify its ``p150.approval.v1`` HMAC attestation against
    the pinned authority registry and external approval key. A correct
    digest, APPROVED label or reviewer name alone never authorizes.
    """
    report = {"schema_version": None, "policy_version": None,
              "admission_entries": 0, "accepted": 0, "rejected": 0,
              "revoked_or_superseded": 0}
    try:
        raw_bytes = path.read_bytes()
    except Exception as exc:
        return None, report, [f"admission manifest unreadable: "
                              f"{type(exc).__name__}"]
    if hashlib.sha256(raw_bytes).hexdigest() != expected_sha256.lower():
        return None, report, ["admission manifest sha256 does not match "
                              "--admission-sha256"]
    try:
        doc = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        return None, report, [f"admission manifest unreadable: {exc}"]
    if not isinstance(doc, dict):
        return None, report, ["admission manifest must be a JSON object"]
    report["schema_version"] = doc.get("schema_version")
    report["policy_version"] = doc.get("policy_version")
    errors: list[str] = []
    if doc.get("schema_version") != ADMISSION_MANIFEST_SCHEMA:
        errors.append(f"schema_version must be {ADMISSION_MANIFEST_SCHEMA!r}")
    if doc.get("policy_version") != POLICY_VERSION:
        errors.append(f"policy_version must be {POLICY_VERSION!r}")
    if doc.get("admitted_records") != 0 or \
            doc.get("production_activation") is not False:
        errors.append("manifest must have admitted_records=0 and "
                      "production_activation=false")
    admissions = doc.get("admissions")
    if not isinstance(admissions, list):
        errors.append("admissions must be a list")
        admissions = []
    report["admission_entries"] = len(admissions)
    status = doc.get("status")
    expected_status = ("AUTHORIZED_ADMISSIONS_PRESENT" if admissions
                       else "NO_AUTHORIZED_ADMISSIONS")
    if status != expected_status:
        errors.append(f"status must be {expected_status!r} for "
                      f"{len(admissions)} admission entries")
    grants: dict[str, list[dict]] = {}
    superseded = p150_approval.superseded_ids(doc)
    for index, entry in enumerate(admissions):
        tag = f"admissions[{index}]"
        if not isinstance(entry, dict):
            report["rejected"] += 1
            errors.append(f"{tag}: not an object")
            continue
        entry_errors: list[str] = []
        sid = _canonical_sid(entry.get("security_id"))
        if sid is None:
            entry_errors.append("invalid security_id")
        if not isinstance(entry.get("symbol"), str) \
                or not entry["symbol"].strip():
            entry_errors.append("missing symbol")
        interval = entry.get("approved_lifecycle_interval")
        vf = vt = None
        if not isinstance(interval, dict):
            entry_errors.append("missing approved_lifecycle_interval")
        else:
            vf = _iso_day(interval.get("valid_from"))
            vt_raw = interval.get("valid_to")
            vt = None if vt_raw in (None, "") else _iso_day(vt_raw)
            if vf is None:
                entry_errors.append("invalid lifecycle valid_from")
            if vt_raw not in (None, "") and vt is None:
                entry_errors.append("invalid lifecycle valid_to")
            if vf and vt and vt < vf:
                entry_errors.append("lifecycle interval inverted")
        evidence_ids = entry.get("evidence_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids or \
                any(not isinstance(x, str) or not x.strip()
                    for x in evidence_ids):
            entry_errors.append("missing evidence_ids")
        artifact = entry.get("source_artifact")
        artifact_ok = False
        if not isinstance(artifact, dict):
            entry_errors.append("missing source_artifact")
        else:
            apath = artifact.get("path")
            asha = artifact.get("sha256")
            artifact_ok = (
                isinstance(apath, str) and apath.strip()
                and not Path(apath).is_absolute()
                and ".." not in Path(apath).parts
                and isinstance(asha, str) and len(asha) == 64
                and all(c in _HEX64 for c in asha.lower()))
            if not artifact_ok:
                entry_errors.append("invalid source_artifact binding")
        if not isinstance(entry.get("decision_id"), str) \
                or not entry["decision_id"].strip():
            entry_errors.append("missing independent decision id")
        if not isinstance(entry.get("reviewer"), str) \
                or not entry["reviewer"].strip():
            entry_errors.append("missing authorized reviewer")
        if not _aware_not_future(entry.get("decided_at")):
            entry_errors.append("invalid approval timestamp")
        if entry.get("policy_version") != POLICY_VERSION:
            entry_errors.append("policy_version mismatch")
        use = entry.get("permitted_use")
        if use in IDENTITY_AUTHORIZING_USES:
            pass
        elif isinstance(use, str) and (
                "research" in use
                or use in {"exception_ledger_tier_a_research",
                           "tier_a_exception_ledger_research",
                           "release_gate_tier_a", "research_only"}):
            entry_errors.append("research approval cannot authorize "
                                "production identity")
        else:
            entry_errors.append("permitted_use does not authorize "
                                "security-master identity")
        if entry.get("authorization") != "APPROVED":
            entry_errors.append("authorization is not APPROVED")
        if entry.get("independent_review") is not True:
            entry_errors.append("independent_review is not true")
        if entry.get("revoked_at") or entry.get("superseded_by"):
            report["revoked_or_superseded"] += 1
            entry_errors.append("decision revoked or superseded")
        entry_errors.extend(p150_approval.decision_lifecycle_errors(entry))
        did = entry.get("decision_id")
        if isinstance(did, str) and did.strip() in superseded:
            entry_errors.append("decision superseded by newer decision")
        # HMAC trust anchor: asserted APPROVED/reviewer fields never
        # authorize — the approval attestation must verify against the
        # pinned authority registry and external key.
        bound, bound_errors = p150_approval.normalize_admission_bound(
            entry)
        if bound is None:
            entry_errors.extend(bound_errors)
        else:
            entry_errors.extend(p150_approval.verify_approval(
                p150_approval.ADMISSION_KIND, bound,
                entry.get("approval"), approval_registry, approval_key))
        if entry_errors:
            report["rejected"] += 1
            errors.extend(f"{tag}: {e}" for e in entry_errors)
            continue
        grants.setdefault(sid, []).append({
            "valid_from": vf, "valid_to": vt,
            "permitted_use": use,
            "decision_id": entry["decision_id"].strip(),
            "symbol": entry["symbol"].strip().upper()})
        report["accepted"] += 1
    if report["accepted"] == 0 and not admissions:
        pass  # legitimately empty manifest
    elif report["accepted"] == 0:
        errors.append("no admissible authorization decisions")
    if errors:
        return None, report, errors
    return grants, report, []


def _grant_covers(grant: dict, lifecycle_from: date | None,
                  lifecycle_to: date | None) -> bool:
    """True when an authorization grant's approved interval covers the
    row's lifecycle interval for an identity-authorizing use."""
    if grant["permitted_use"] not in IDENTITY_AUTHORIZING_USES:
        return False
    if lifecycle_from is None or lifecycle_from < grant["valid_from"]:
        return False
    approved_to = grant["valid_to"]
    if approved_to is None:
        return True
    return lifecycle_to is not None and lifecycle_to <= approved_to


def load_admission(path: Path,
                   expected_sha256: str | None = None
                   ) -> tuple[set[str] | None, list[str]]:
    """Load the independent admission manifest.

    Expected shape: ``{"admitted_security_ids": ["131", ...]}``. When
    ``expected_sha256`` is given the manifest bytes must match it —
    the same authenticated-artifact pinning applied to every other
    provisioning input. Returns (admitted_id_set_or_None, errors);
    None means unconfigured, in which case no identity may be verified.
    """
    try:
        raw_bytes = path.read_bytes()
    except Exception as exc:
        return None, [f"admission manifest unreadable: {type(exc).__name__}"]
    if expected_sha256 is not None:
        actual = hashlib.sha256(raw_bytes).hexdigest()
        if actual != expected_sha256.lower():
            return None, ["admission manifest sha256 does not match "
                          "--admission-sha256"]
    try:
        raw = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        return None, [f"admission manifest unreadable: {type(exc).__name__}"]
    if not isinstance(raw, dict):
        return None, ["admission manifest must be a JSON object"]
    ids = raw.get("admitted_security_ids")
    if not isinstance(ids, list):
        return None, ["admission manifest missing admitted_security_ids list"]
    admitted: set[str] = set()
    for item in ids:
        sid = _canonical_sid(item)
        if sid is None:
            return None, [f"admission manifest has non-canonical "
                          f"security_id {item!r}"]
        admitted.add(sid)
    return admitted, []


def convert_row(row: dict, *, line: int,
                admitted: set[str] | None) -> tuple[dict | None, list[str]]:
    """Map one master-data CSV row to a runtime record dict.

    Returns (record, errors). ``admitted=None`` means no admission
    manifest was supplied: the record is still emitted for coverage, but
    every verification flag stays False.
    """
    errors: list[str] = []
    tag = f"line {line} ({row.get('symbol') or '?'})"
    missing = _REQUIRED_COLUMNS - set(row)
    if missing:
        return None, [f"{tag}: missing columns {sorted(missing)}"]

    symbol = str(row.get("symbol") or "").strip().upper()
    if not symbol:
        errors.append(f"{tag}: empty symbol")
    sid = _canonical_sid(row.get("security_id"))
    if sid is None:
        errors.append(f"{tag}: security_id must be a canonical positive "
                      "integer")

    instrument = str(row.get("instrument_type") or "").strip().lower()
    instrument_type = _INSTRUMENT_MAP.get(instrument)
    if instrument_type is None:
        errors.append(f"{tag}: unmapped instrument_type {instrument!r}")

    status = _STATUS_MAP.get(str(row.get("active_status") or "").strip().upper())
    if status is None:
        errors.append(f"{tag}: unmapped active_status "
                      f"{row.get('active_status')!r}")

    evidence_status = str(row.get("lifecycle_evidence_status") or "").strip()
    tier = _TIER_MAP.get(evidence_status)
    if tier is None:
        errors.append(f"{tag}: unmapped lifecycle_evidence_status "
                      f"{evidence_status!r}")

    lifecycle_from = _parse_day(row.get("lifecycle_valid_from"),
                                "lifecycle_valid_from", errors, tag)
    coverage_from = lifecycle_from
    if coverage_from is None and not (row.get("lifecycle_valid_from") or "").strip():
        coverage_from = _parse_day(row.get("classification_trading_start_date"),
                                   "classification_trading_start_date",
                                   errors, tag)
    if coverage_from is None:
        errors.append(f"{tag}: no usable valid_from date")
    valid_to = _parse_day(row.get("lifecycle_valid_to"), "lifecycle_valid_to",
                          errors, tag)
    if valid_to is not None and coverage_from is not None \
            and valid_to < coverage_from:
        errors.append(f"{tag}: valid_to precedes valid_from")

    uri = str(row.get("lifecycle_evidence_uri") or "").strip()
    evidence_id = uri or f"master-data-security-master:{sid or '?'}"

    is_admitted = False
    decision_ids: list[str] = []
    if isinstance(admitted, dict):
        # authenticated_admission_manifest.v1: identity flags require a
        # grant whose approved lifecycle interval covers this row's
        # lifecycle interval and whose permitted_use authorizes
        # security-master identity.
        for grant in admitted.get(sid, []):
            # v1 grants bind (security_id, symbol): a grant issued for a
            # different symbol never covers this row.
            if grant.get("symbol") not in (None, symbol):
                continue
            if _grant_covers(grant, lifecycle_from, valid_to):
                is_admitted = True
                decision_ids.append(grant["decision_id"])
    elif admitted is not None:
        is_admitted = sid in admitted
    primary = evidence_status == "verified_primary_notice"
    record = {
        "security_id": sid or "",
        "symbol": symbol,
        "instrument_type": instrument_type or "other",
        "status": status or "inactive",
        "valid_from": coverage_from.isoformat() if coverage_from else "1970-01-01",
        "valid_to": valid_to.isoformat() if valid_to else None,
        "evidence_id": evidence_id,
        "evidence_tier": tier or "unverified",
        # Flags require ALL of: independent admission, primary lifecycle
        # evidence, and (for dates) a valid lifecycle_valid_from. The
        # trading-start fallback and CSV assertions alone never verify.
        "stable_id_verified": bool(is_admitted and primary and uri),
        "effective_date_verified": bool(is_admitted and primary
                                        and lifecycle_from is not None),
    }
    if decision_ids:
        record["admission_decision_ids"] = sorted(set(decision_ids))
    if errors:
        return None, errors
    try:
        temporal_registry.SecurityMasterRecord(
            security_id=record["security_id"], symbol=record["symbol"],
            instrument_type=record["instrument_type"], status=record["status"],
            valid_from=date.fromisoformat(record["valid_from"]),
            valid_to=(date.fromisoformat(record["valid_to"])
                      if record["valid_to"] else None),
            evidence_id=record["evidence_id"],
            evidence_tier=record["evidence_tier"],
            stable_id_verified=record["stable_id_verified"],
            effective_date_verified=record["effective_date_verified"])
    except Exception as exc:
        return None, [f"{tag}: emitted record failed validation: {exc}"]
    return record, []


def _atomic_write(path: Path, text: str) -> None:
    "Publish via same-directory temp file + os.replace; never clobber on error."
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        finally:
            raise


def build(input_path: Path, *, expected_sha256: str,
          admitted: set[str] | None) -> tuple[list[dict] | None, dict, str]:
    raw = input_path.read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    report = {
        "source": str(input_path),
        "source_sha256": source_sha,
        "expected_sha256": expected_sha256.lower(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "admission_configured": admitted is not None,
        "admitted_identity_count": len(admitted) if admitted is not None else 0,
        "record_count": 0, "error_count": 0, "errors": [],
        "tier_counts": {},
        "stable_id_verified_count": 0,
        "effective_date_verified_count": 0,
        "admitted_records": 0,
        "note": "Derived runtime configuration only; not an admission "
                "decision. Verification flags require the independent "
                "admission manifest plus primary lifecycle evidence.",
    }
    if source_sha != expected_sha256.lower():
        report["errors"] = ["input sha256 does not match --expected-sha256"]
        report["error_count"] = 1
        return None, report, source_sha
    records: list[dict] = []
    errors: list[str] = []
    seen_sids: set[str] = set()
    structural_error = False
    # Parse the exact bytes that were digest-verified — never reopen the
    # file, so there is no hash/parse substitution window.
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as handle:
        reader = csv.DictReader(handle)
        for index, row in enumerate(reader, start=2):
            record, row_errors = convert_row(row, line=index,
                                             admitted=admitted)
            errors.extend(row_errors)
            if record is not None:
                sid = record["security_id"]
                if sid in seen_sids:
                    errors.append(f"line {index}: duplicate security_id {sid}")
                    structural_error = True
                    continue
                seen_sids.add(sid)
                records.append(record)
    report["record_count"] = len(records)
    report["error_count"] = len(errors)
    report["errors"] = errors[:50]
    if structural_error:
        return None, report, source_sha
    if not records:
        errors.append("security master export is empty")
        report["error_count"] = len(errors)
        report["errors"] = errors[:50]
        return None, report, source_sha
    # Reject conflicting identities and overlapping lifecycle intervals.
    try:
        temporal_registry.validate_security_master_snapshot(
            [temporal_registry.SecurityMasterRecord(
                security_id=r["security_id"], symbol=r["symbol"],
                instrument_type=r["instrument_type"], status=r["status"],
                valid_from=date.fromisoformat(r["valid_from"]),
                valid_to=(date.fromisoformat(r["valid_to"])
                          if r["valid_to"] else None),
                evidence_id=r["evidence_id"],
                evidence_tier=r["evidence_tier"],
                stable_id_verified=r["stable_id_verified"],
                effective_date_verified=r["effective_date_verified"])
             for r in records])
    except Exception as exc:
        errors.append(f"security master snapshot invalid: {exc}")
        report["error_count"] = len(errors)
        report["errors"] = errors[:50]
        return None, report, source_sha
    records.sort(key=lambda r: (r["symbol"], r["valid_from"], r["security_id"]))
    for record in records:
        tier = record["evidence_tier"]
        report["tier_counts"][tier] = report["tier_counts"].get(tier, 0) + 1
        report["stable_id_verified_count"] += int(record["stable_id_verified"])
        report["effective_date_verified_count"] += int(
            record["effective_date_verified"])
    return records, report, source_sha


def _valid_sha256(value: str) -> bool:
    return isinstance(value, str) and len(value) == 64 and \
        all(ch in _HEX64 for ch in value.lower())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path,
                        help="master-data security_master.csv path")
    parser.add_argument("--expected-sha256", required=True,
                        help="trusted SHA-256 of the input artifact")
    parser.add_argument("--admission", type=Path,
                        help="independent admission manifest JSON; without "
                             "it no identity verification flags are emitted")
    parser.add_argument("--admission-sha256",
                        help="trusted SHA-256 of the admission manifest; "
                             "required whenever --admission is given")
    parser.add_argument("--approval-authorities", type=Path,
                        help="p150.approval_authorities.v1 registry JSON; "
                             "required to verify v1 manifest HMAC "
                             "attestations")
    parser.add_argument("--approval-authorities-sha256",
                        help="trusted SHA-256 of the authority registry; "
                             "required with --approval-authorities")
    parser.add_argument("--approval-key-file", type=Path,
                        help="HMAC approval key file outside the "
                             "repository (or NEPSE_APPROVAL_KEY env)")
    parser.add_argument("--output", required=True, type=Path,
                        help="destination NEPSE_SECURITY_MASTER_JSON file")
    parser.add_argument("--report", type=Path,
                        help="optional JSON provisioning report path")
    args = parser.parse_args(argv)

    if not _valid_sha256(args.expected_sha256):
        print("error: --expected-sha256 must be 64 lowercase hex",
              file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"error: input not found: {args.input}", file=sys.stderr)
        return 2
    admitted = None
    if args.admission is not None:
        if not args.admission.is_file():
            print(f"error: admission manifest not found: {args.admission}",
                  file=sys.stderr)
            return 2
        if not _valid_sha256(args.admission_sha256 or ""):
            print("error: --admission-sha256 must be 64 lowercase hex "
                  "when --admission is given", file=sys.stderr)
            return 2
        # Detect the manifest schema from the digest-verified bytes.
        try:
            manifest_doc = json.loads(args.admission.read_bytes()
                                      .decode("utf-8"))
        except Exception:
            manifest_doc = None
        if isinstance(manifest_doc, dict) and \
                manifest_doc.get("schema_version") == ADMISSION_MANIFEST_SCHEMA:
            # Approval trust anchor is only consulted when the operator
            # supplies it; manifests with entries but no anchor fail
            # closed inside load_admission_manifest.
            registry = key = None
            approval_errors = []
            if args.approval_authorities or args.approval_key_file:
                registry, key, approval_errors = \
                    p150_approval.approval_context(
                        args.approval_authorities,
                        args.approval_authorities_sha256,
                        key_file=(str(args.approval_key_file)
                                  if args.approval_key_file else None))
                if approval_errors:
                    print(json.dumps({"approval_errors": approval_errors},
                                     indent=2))
                    print("error: approval trust anchor unavailable",
                          file=sys.stderr)
                    return 1
            admitted, admission_report, admission_errors = \
                load_admission_manifest(
                    args.admission,
                    expected_sha256=args.admission_sha256,
                    approval_registry=registry, approval_key=key)
            if admission_errors:
                print(json.dumps({"admission_report": admission_report,
                                  "admission_errors": admission_errors},
                                 indent=2))
                print("error: invalid admission manifest", file=sys.stderr)
                return 1
        else:
            admitted, admission_errors = load_admission(
                args.admission, expected_sha256=args.admission_sha256)
            if admission_errors:
                print(json.dumps({"admission_errors": admission_errors},
                                 indent=2))
                print("error: invalid admission manifest", file=sys.stderr)
                return 1
    records, report, _ = build(args.input,
                               expected_sha256=args.expected_sha256,
                               admitted=admitted)
    if report["error_count"] or records is None:
        print(json.dumps(report, indent=2, sort_keys=True))
        print("error: refusing to emit an invalid security master",
              file=sys.stderr)
        return 1
    payload = json.dumps(records, indent=2) + "\n"
    try:
        _atomic_write(args.output, payload)
    except OSError as exc:
        print(f"error: atomic publish failed: {exc}", file=sys.stderr)
        return 1
    report["output_sha256"] = hashlib.sha256(payload.encode()).hexdigest()
    report["pin_as"] = {
        "NEPSE_SECURITY_MASTER_JSON": str(args.output.resolve()),
    }
    # Provenance sidecar: binds the artifact to its authenticated inputs
    # (source CSV digest + admission manifest digest). The runtime loader
    # can require this sidecar before honoring verification flags.
    provenance = {
        "schema_version": "artifact_provenance.v1",
        "producer": "build_security_master_runtime_config.py",
        "artifact": args.output.name,
        "artifact_sha256": report["output_sha256"],
        "source_sha256": report["source_sha256"],
        "admission_sha256": (args.admission_sha256.lower()
                             if args.admission is not None else None),
        "admission_configured": admitted is not None,
        "stable_id_verified_count":
            report["stable_id_verified_count"],
        "effective_date_verified_count":
            report["effective_date_verified_count"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    prov_path = args.output.with_name(args.output.name
                                      + ".provenance.json")
    try:
        _atomic_write(prov_path,
                      json.dumps(provenance, indent=2, sort_keys=True) + "\n")
    except OSError as exc:
        print(f"error: provenance sidecar publish failed: {exc}",
              file=sys.stderr)
        return 1
    if args.report:
        try:
            _atomic_write(args.report,
                          json.dumps(report, indent=2, sort_keys=True) + "\n")
        except OSError as exc:
            print(f"warning: report write failed: {exc}", file=sys.stderr)
    print(json.dumps({k: report[k] for k in
                      ("record_count", "tier_counts",
                       "stable_id_verified_count",
                       "effective_date_verified_count", "source_sha256",
                       "output_sha256")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
