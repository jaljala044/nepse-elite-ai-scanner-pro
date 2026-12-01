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

    is_admitted = admitted is not None and sid in admitted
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
